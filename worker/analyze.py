"""LLM-driven feature extraction for items. One ollama call per item;
constrained JSON output validated against Pydantic, with retries."""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass

from pydantic import BaseModel, Field, ValidationError, field_validator

from .ollama import OllamaClient, strip_reasoning
from .topics import normalize as normalize_topics

log = logging.getLogger(__name__)

VALID_TONES = ("technical", "philosophical", "journalistic", "casual", "sensational")
VALID_CONTENT_TYPES = ("paper", "blog", "news", "tutorial", "opinion", "discussion", "release")


class ToneScores(BaseModel):
    technical: float = 0.0
    philosophical: float = 0.0
    journalistic: float = 0.0
    casual: float = 0.0
    sensational: float = 0.0

    def normalized(self) -> "ToneScores":
        total = sum(getattr(self, t) for t in VALID_TONES)
        if total <= 0:
            return ToneScores(journalistic=1.0)
        return ToneScores(**{t: max(0.0, getattr(self, t)) / total for t in VALID_TONES})

    def dominant(self) -> str:
        n = self.normalized()
        return max(VALID_TONES, key=lambda t: getattr(n, t))


class FeatureExtraction(BaseModel):
    summary: str
    summary_source: str = "llm"
    topics: list[str] = Field(default_factory=list)
    content_type: str = "blog"
    reading_minutes: int = 1
    depth: float = 0.5
    novelty: float = 0.5
    quality: float = 0.5
    tone_scores: ToneScores = Field(default_factory=ToneScores)

    @field_validator("summary_source")
    @classmethod
    def _validate_summary_source(cls, v: str) -> str:
        return v if v in ("rss", "llm") else "llm"

    @field_validator("content_type")
    @classmethod
    def _validate_content_type(cls, v: str) -> str:
        v = (v or "").lower().strip()
        return v if v in VALID_CONTENT_TYPES else "blog"

    @field_validator("depth", "novelty", "quality")
    @classmethod
    def _clamp_unit(cls, v: float) -> float:
        return max(0.0, min(1.0, float(v)))

    @field_validator("reading_minutes")
    @classmethod
    def _clamp_minutes(cls, v: int) -> int:
        return max(1, int(v))


@dataclass
class ItemPayload:
    title: str
    rss_summary: str | None
    content_text: str
    word_count: int


SYSTEM_PROMPT = (
    "You are a content analyst. You output JSON only — no prose, no markdown fences. "
    "Be terse. The JSON must match the requested schema exactly."
)

USER_TEMPLATE = """Analyse this article and output JSON.

Title: {title}

RSS-provided summary (may be empty):
{rss_summary}

Body text (truncated to {body_chars} chars):
{body}

Schema:
{{
  "summary":         "1-2 sentences. If the RSS summary above is >= 40 words and substantive (not just the first line of the body), copy it verbatim and set summary_source=\\"rss\\". Otherwise write your own and set summary_source=\\"llm\\".",
  "summary_source":  "rss" or "llm",
  "topics":          ["1-5 lowercase tags, e.g. ml, philosophy, rust"],
  "content_type":    one of: paper, blog, news, tutorial, opinion, discussion, release,
  "reading_minutes": integer estimate,
  "depth":           0..1 (shallow news -> deep analysis),
  "novelty":         0..1 (rehash -> fresh idea),
  "quality":         0..1 (low-effort -> substantive),
  "tone_scores":     {{"technical": 0..1, "philosophical": 0..1, "journalistic": 0..1, "casual": 0..1, "sensational": 0..1}}  -- will be normalized to sum to 1
}}
"""


def build_prompt(item: ItemPayload, body_chars: int = 6000) -> str:
    return USER_TEMPLATE.format(
        title=item.title or "(no title)",
        rss_summary=(item.rss_summary or "").strip() or "(none)",
        body=(item.content_text or "")[:body_chars],
        body_chars=body_chars,
    )


def parse_llm_output(raw: str) -> FeatureExtraction:
    """Parse the model's JSON output. Handles reasoning preambles and
    stray Markdown fences. Raises ValueError on unrecoverable failure.
    """
    stripped = strip_reasoning(raw)
    # Some models still wrap JSON in ```json fences despite the format=json hint.
    stripped = stripped.strip()
    if stripped.startswith("```"):
        # peel one fenced block
        first_nl = stripped.find("\n")
        if first_nl != -1:
            stripped = stripped[first_nl + 1 :]
        if stripped.endswith("```"):
            stripped = stripped[:-3]
        stripped = stripped.strip()
    # Last resort: locate the first balanced JSON object.
    if not stripped.startswith("{"):
        start = stripped.find("{")
        end = stripped.rfind("}")
        if start == -1 or end == -1 or end <= start:
            raise ValueError("no JSON object found in model output")
        stripped = stripped[start : end + 1]
    try:
        data = json.loads(stripped)
    except json.JSONDecodeError as e:
        raise ValueError(f"invalid JSON: {e}") from e
    try:
        return FeatureExtraction.model_validate(data)
    except ValidationError as e:
        raise ValueError(f"schema mismatch: {e}") from e


@dataclass
class AnalyzedFeatures:
    summary: str
    summary_source: str
    topics: list[str]
    content_type: str
    reading_minutes: int
    depth: float
    novelty: float
    quality: float
    tone_scores: dict[str, float]
    dominant_tone: str
    model: str


def _clamp_reading_minutes(minutes: int, word_count: int) -> int:
    """Sanity clamp: at the spec's 250wpm baseline, ensure the LLM didn't
    invent a wildly low estimate."""
    floor = max(1, word_count // 250)
    return max(minutes, floor)


def analyze(
    item: ItemPayload,
    client: OllamaClient,
    *,
    retries: int = 2,
) -> AnalyzedFeatures:
    """Run the LLM, parse + validate, apply sanity clamps and topic normalization.

    Raises ValueError if every retry fails — caller marks the item as 'failed'.
    """
    user_msg = build_prompt(item)
    last_err: Exception | None = None
    for attempt in range(retries + 1):
        try:
            resp = client.chat_json(system=SYSTEM_PROMPT, user=user_msg)
            features = parse_llm_output(resp.content)
            tone_normalized = features.tone_scores.normalized()
            return AnalyzedFeatures(
                summary=features.summary.strip(),
                summary_source=features.summary_source,
                topics=normalize_topics(features.topics)[:5],
                content_type=features.content_type,
                reading_minutes=_clamp_reading_minutes(features.reading_minutes, item.word_count),
                depth=features.depth,
                novelty=features.novelty,
                quality=features.quality,
                tone_scores={t: getattr(tone_normalized, t) for t in VALID_TONES},
                dominant_tone=tone_normalized.dominant(),
                model=resp.model,
            )
        except Exception as e:  # noqa: BLE001
            last_err = e
            log.warning("analyze attempt %d/%d failed: %s", attempt + 1, retries + 1, e)
    raise ValueError(f"analysis failed after {retries + 1} attempts: {last_err}")
