"""api.llm.query_to_weights with respx-mocked ollama."""
from __future__ import annotations

import json

import respx
from httpx import Response

from api.llm import query_to_weights
from api.ranking import TARGET_LENGTHS
from worker.ollama import OllamaClient


def _mk_client():
    return OllamaClient(host="http://test-ollama.invalid", model="deepseek-r1")


@respx.mock
def test_parses_clean_json():
    payload = {
        "depth": 0.8,
        "tone": {"philosophical": 0.9, "unknown_tone": 0.5},
        "topic_boost": {"Philosophy": 0.7},
        "target_length": "long",
        "length_pref": 0.6,
        "reasoning": "Boosts depth and philosophical tone.",
    }
    respx.post("http://test-ollama.invalid/api/chat").mock(
        return_value=Response(
            200,
            json={
                "message": {"content": json.dumps(payload)},
                "model": "deepseek-r1",
            },
        )
    )
    out = query_to_weights("long-form philosophy", client=_mk_client())
    assert not out.degraded
    assert out.weights.depth == 0.8
    # unknown tone keys filtered, known one kept
    assert "philosophical" in out.weights.tone
    assert "unknown_tone" not in out.weights.tone
    # topic keys lowercased
    assert "philosophy" in out.weights.topic_boost
    assert out.weights.target_length == "long"
    assert out.reasoning.startswith("Boosts")


@respx.mock
def test_strips_reasoning_preamble():
    raw = '<think>thinking thinking</think>\n{"depth": 0.4, "reasoning": "x"}'
    respx.post("http://test-ollama.invalid/api/chat").mock(
        return_value=Response(
            200,
            json={"message": {"content": raw}, "model": "deepseek-r1"},
        )
    )
    out = query_to_weights("anything", client=_mk_client())
    assert not out.degraded
    assert out.weights.depth == 0.4


@respx.mock
def test_falls_back_on_invalid_json():
    respx.post("http://test-ollama.invalid/api/chat").mock(
        return_value=Response(
            200,
            json={"message": {"content": "this is not json at all"}, "model": "x"},
        )
    )
    out = query_to_weights("anything", client=_mk_client())
    assert out.degraded
    assert "defaults" in out.reasoning.lower() or "not valid json" in out.reasoning.lower()


@respx.mock
def test_falls_back_on_http_error():
    respx.post("http://test-ollama.invalid/api/chat").mock(return_value=Response(500))
    out = query_to_weights("anything", client=_mk_client())
    assert out.degraded


@respx.mock
def test_target_length_validated():
    payload = {"target_length": "epic", "reasoning": "x"}
    respx.post("http://test-ollama.invalid/api/chat").mock(
        return_value=Response(200, json={"message": {"content": json.dumps(payload)}, "model": "m"}),
    )
    out = query_to_weights("anything", client=_mk_client())
    assert out.weights.target_length in TARGET_LENGTHS


def test_empty_query_returns_defaults():
    out = query_to_weights("", client=_mk_client())
    assert not out.degraded
    assert out.weights.depth == 0.0  # default
