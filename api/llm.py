"""Query -> ranker weights via ollama. Falls back to defaults on any failure
so the session route never 500s on a flaky LLM."""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass

from pydantic import ValidationError

from .config import get_settings
from .ranking import TARGET_LENGTHS, VALID_TONES, Weights, default_weights
from worker.ollama import OllamaClient, strip_reasoning

log = logging.getLogger(__name__)


SYSTEM_PROMPT = (
    "You map free-text reading preferences to a small JSON object of ranker "
    "weights. You output JSON only — no prose, no markdown fences. "
    "Be terse and decisive."
)

USER_TEMPLATE = """The user wants to read content matching:
"{query}"

Output JSON with weights for the ranker. Omit any field to use defaults.

Schema:
{{
  "feed_trust":   number in [-1, 1],
  "depth":        number in [-1, 1] (negative = shallow news preferred),
  "novelty":      number in [-1, 1],
  "quality":      number in [-1, 1],
  "recency":      number in [-1, 1] (0 = recency doesn't matter),
  "half_life":    number in hours (e.g. 6 = very fresh, 168 = "this week"),
  "tone":         {{"technical": -1..1, "philosophical": -1..1, "journalistic": -1..1, "casual": -1..1, "sensational": -1..1}},
  "topic_boost":  {{"<lowercase tag>": -1..1, ...}},
  "target_length": "short" | "medium" | "long" | "any",
  "length_pref":   0..1,
  "reasoning":     "1-2 sentences explaining the choices"
}}

Example for query "long-form philosophical essays":
{{"depth": 0.8, "tone": {{"philosophical": 0.9}}, "target_length": "long", "length_pref": 0.7, "reasoning": "Pushes depth and philosophy tone; rewards long-form articles."}}
"""


@dataclass
class WeightsResult:
    weights: Weights
    reasoning: str
    degraded: bool


def _coerce(raw: dict) -> Weights:
    # Filter tones to known keys; same for topic_boost (already free-form so kept).
    tone = raw.get("tone")
    if isinstance(tone, dict):
        raw["tone"] = {k: float(v) for k, v in tone.items() if k in VALID_TONES}
    topic = raw.get("topic_boost")
    if isinstance(topic, dict):
        raw["topic_boost"] = {
            str(k).lower(): float(v) for k, v in topic.items()
        }
    tl = raw.get("target_length")
    if isinstance(tl, str) and tl not in TARGET_LENGTHS:
        raw["target_length"] = "any"
    return Weights.model_validate(raw)


def _parse(raw_text: str) -> tuple[Weights, str]:
    stripped = strip_reasoning(raw_text).strip()
    if stripped.startswith("```"):
        first_nl = stripped.find("\n")
        if first_nl != -1:
            stripped = stripped[first_nl + 1 :]
        if stripped.endswith("```"):
            stripped = stripped[:-3]
        stripped = stripped.strip()
    if not stripped.startswith("{"):
        start = stripped.find("{")
        end = stripped.rfind("}")
        if start == -1 or end == -1:
            raise ValueError("no JSON object in LLM output")
        stripped = stripped[start : end + 1]
    data = json.loads(stripped)
    reasoning = ""
    if isinstance(data.get("reasoning"), str):
        reasoning = data.pop("reasoning")
    return _coerce(data), reasoning


def query_to_weights(query: str, *, client: OllamaClient | None = None) -> WeightsResult:
    """Call ollama to translate `query` into a Weights object.

    Any failure returns the default Weights with `degraded=True` so the
    caller's UI can surface that the LLM step didn't work.
    """
    if not query.strip():
        return WeightsResult(weights=default_weights(), reasoning="", degraded=False)

    if client is None:
        settings = get_settings()
        client = OllamaClient(host=settings.ollama_host, model=settings.ollama_model)

    user_msg = USER_TEMPLATE.format(query=query)
    try:
        resp = client.chat_json(system=SYSTEM_PROMPT, user=user_msg)
    except Exception as e:  # noqa: BLE001
        log.warning("query_to_weights LLM call failed: %s", e)
        return WeightsResult(
            weights=default_weights(),
            reasoning=f"LLM unavailable — using defaults. ({e})",
            degraded=True,
        )

    try:
        weights, reasoning = _parse(resp.content)
    except (ValueError, ValidationError, json.JSONDecodeError) as e:
        log.warning("query_to_weights parse failed: %s; raw=%r", e, resp.content[:200])
        return WeightsResult(
            weights=default_weights(),
            reasoning=f"LLM output was not valid JSON — using defaults. ({e})",
            degraded=True,
        )

    return WeightsResult(weights=weights, reasoning=reasoning, degraded=False)
