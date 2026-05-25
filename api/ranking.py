"""Linear ranker. The user sets every weight by hand via the Weights panel;
this module just scores and sorts."""
from __future__ import annotations

import math
from datetime import datetime
from typing import Iterable

from pydantic import BaseModel, ConfigDict, Field

# ---- Weights schema -------------------------------------------------------

VALID_TONES = ("technical", "philosophical", "journalistic", "casual", "sensational")
TARGET_LENGTHS = ("short", "medium", "long", "any")


class Weights(BaseModel):
    """Ranker weights. Every field has a neutral default so the panel can
    omit any weight the user hasn't touched."""
    model_config = ConfigDict(extra="ignore")

    feed_trust: float = 1.0
    depth: float = 0.0
    novelty: float = 0.0
    quality: float = 1.0
    recency: float = 1.0
    half_life: float = 24.0  # hours

    # Weight on the learned p_up column. Defaults to 0 — the learned model
    # only influences ranking once the user opts in by raising this.
    p_up: float = 0.0

    tone: dict[str, float] = Field(default_factory=dict)
    topic_boost: dict[str, float] = Field(default_factory=dict)

    target_length: str = "any"
    length_pref: float = 0.0


def default_weights() -> Weights:
    return Weights()


# ---- Length match ---------------------------------------------------------

def length_match(reading_minutes: int, target: str) -> float:
    """Bucket-style match. Returns 0 when target='any'."""
    if target == "any":
        return 0.0
    m = max(0, int(reading_minutes))
    if target == "short":
        return max(0.0, min(1.0, (12 - m) / 12.0)) if m <= 12 else 0.0
    if target == "medium":
        if 5 <= m <= 15:
            return 1.0
        if m < 5:
            return m / 5.0
        return max(0.0, (25 - m) / 10.0)
    if target == "long":
        if m >= 25:
            return 1.0
        return max(0.0, (m - 10) / 15.0)
    return 0.0


# ---- Item view ------------------------------------------------------------

class FeatureView(BaseModel):
    """Per-item ranker input. The worker/API constructs these from
    Item + ItemFeatures rows."""
    model_config = ConfigDict(extra="ignore")

    item_id: str
    feed_id: str
    feed_trust: float = 0.5
    published_at: datetime | None = None
    topics: list[str] = Field(default_factory=list)
    depth: float = 0.5
    novelty: float = 0.5
    quality: float = 0.5
    tone_scores: dict[str, float] = Field(default_factory=dict)
    reading_minutes: int = 1
    # None until the first p_up model fit lands. Treated as 0 contribution.
    p_up: float | None = None


def recency_decay(published_at: datetime | None, now: datetime, half_life_hours: float) -> float:
    if published_at is None:
        return 0.0
    age_hours = max(0.0, (now - published_at).total_seconds() / 3600.0)
    return math.exp(-age_hours / max(1.0, half_life_hours))


def score(item: FeatureView, weights: Weights, *, now: datetime) -> float:
    """Linear scoring exactly as documented in spec.md."""
    s = 0.0
    s += weights.feed_trust * item.feed_trust
    s += weights.depth * item.depth
    s += weights.novelty * item.novelty
    s += weights.quality * item.quality
    s += weights.recency * recency_decay(item.published_at, now, weights.half_life)

    if item.p_up is not None:
        s += weights.p_up * item.p_up

    for tone in VALID_TONES:
        s += weights.tone.get(tone, 0.0) * item.tone_scores.get(tone, 0.0)

    item_topics = set(item.topics)
    for topic, w in weights.topic_boost.items():
        if topic in item_topics:
            s += w

    s += weights.length_pref * length_match(item.reading_minutes, weights.target_length)
    return s


def rank(
    items: Iterable[FeatureView],
    weights: Weights,
    *,
    now: datetime,
    k: int | None = None,
) -> list[str]:
    """Return item_ids sorted by descending score, optionally truncated."""
    scored = [(score(it, weights, now=now), it.item_id) for it in items]
    scored.sort(key=lambda x: x[0], reverse=True)
    ids = [iid for _, iid in scored]
    return ids if k is None else ids[:k]
