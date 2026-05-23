"""Tag normalization: synonyms collapsed into canonical forms so the topic
space doesn't fragment over time."""
from __future__ import annotations

import re

SYNONYMS: dict[str, str] = {
    "machine-learning": "ml",
    "machinelearning": "ml",
    "machine learning": "ml",
    "ai": "ml",
    "artificial-intelligence": "ml",
    "deep-learning": "ml",
    "deeplearning": "ml",
    "neural-networks": "ml",
    "llm": "llm",
    "llms": "llm",
    "language-models": "llm",
    "large-language-models": "llm",
    "natural-language-processing": "nlp",
    "natural language processing": "nlp",
    "computer-science": "cs",
    "programming": "programming",
    "software-engineering": "programming",
    "software engineering": "programming",
    "javascript": "js",
    "typescript": "ts",
    "python": "python",
    "rust-lang": "rust",
    "philosophy": "philosophy",
    "phil": "philosophy",
    "linux-kernel": "linux",
    "operating-systems": "systems",
    "os": "systems",
    "distributed-systems": "systems",
    "data-science": "data",
    "datascience": "data",
}

_slug_pattern = re.compile(r"[^a-z0-9]+")


def _slug(tag: str) -> str:
    s = _slug_pattern.sub("-", tag.lower()).strip("-")
    return s


def normalize(tags: list[str]) -> list[str]:
    """Lowercase, slug-ify, collapse synonyms, deduplicate, preserve order."""
    out: list[str] = []
    seen: set[str] = set()
    for raw in tags:
        if not isinstance(raw, str) or not raw.strip():
            continue
        s = _slug(raw)
        if not s:
            continue
        canonical = SYNONYMS.get(s, s)
        if canonical not in seen:
            seen.add(canonical)
            out.append(canonical)
    return out
