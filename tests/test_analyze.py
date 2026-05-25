from worker.analyze import VALID_CONTENT_TYPES, parse_llm_output
from worker.ollama import strip_reasoning


def test_strip_reasoning_simple():
    assert strip_reasoning("<think>foo</think>{\"a\":1}") == '{"a":1}'


def test_strip_reasoning_multiline():
    raw = "<think>\nlots of\nreasoning\n</think>\n{\"a\":1}"
    assert strip_reasoning(raw) == '{"a":1}'


def test_strip_reasoning_no_block():
    assert strip_reasoning("plain text") == "plain text"


def test_strip_reasoning_unclosed():
    # If the model truncated mid-think, drop the partial.
    assert strip_reasoning("<think>incomplete") == ""


def test_parse_clean_json():
    raw = """{
      "summary": "A short take.",
      "summary_source": "llm",
      "topics": ["ML", "Philosophy"],
      "content_type": "blog",
      "reading_minutes": 5,
      "depth": 0.6,
      "novelty": 0.4,
      "quality": 0.7,
      "tone_scores": {"technical": 1, "philosophical": 1, "journalistic": 0, "casual": 0, "sensational": 0}
    }"""
    out = parse_llm_output(raw)
    assert out.summary == "A short take."
    assert out.content_type in VALID_CONTENT_TYPES
    assert 0 <= out.depth <= 1


def test_parse_with_reasoning_preamble():
    raw = '<think>this is fine</think>\n{"summary":"x","summary_source":"llm","topics":[],"content_type":"news","reading_minutes":2,"depth":0.5,"novelty":0.5,"quality":0.5,"tone_scores":{}}'
    out = parse_llm_output(raw)
    assert out.summary == "x"


def test_parse_with_fenced_block():
    raw = '```json\n{"summary":"x","summary_source":"llm","topics":[],"content_type":"news","reading_minutes":2,"depth":0.5,"novelty":0.5,"quality":0.5,"tone_scores":{}}\n```'
    out = parse_llm_output(raw)
    assert out.summary == "x"


def test_parse_unknown_content_type_falls_back():
    raw = '{"summary":"x","summary_source":"llm","topics":[],"content_type":"alien","reading_minutes":2,"depth":0.5,"novelty":0.5,"quality":0.5,"tone_scores":{}}'
    out = parse_llm_output(raw)
    assert out.content_type == "blog"


def test_parse_clamps_unit_range():
    raw = '{"summary":"x","summary_source":"llm","topics":[],"content_type":"blog","reading_minutes":2,"depth":1.7,"novelty":-0.2,"quality":0.5,"tone_scores":{}}'
    out = parse_llm_output(raw)
    assert out.depth == 1.0
    assert out.novelty == 0.0
