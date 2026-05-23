"""Linear ranker. Shared between the API (on-demand session queries) and
the worker (default-mode nightly queue)."""
from __future__ import annotations

import math
import random
from datetime import datetime
from typing import Iterable

from pydantic import BaseModel, ConfigDict, Field

# ---- Weights schema -------------------------------------------------------

VALID_TONES = ("technical", "philosophical", "journalistic", "casual", "sensational")
TARGET_LENGTHS = ("short", "medium", "long", "any")


class Weights(BaseModel):
    """Ranker weights. Everything optional with neutral defaults so the LLM
    can omit fields it doesn't have an opinion about."""
    model_config = ConfigDict(extra="ignore")

    feed_trust: float = 1.0
    depth: float = 0.0
    novelty: float = 0.0
    quality: float = 1.0
    recency: float = 1.0
    half_life: float = 24.0  # hours

    tone: dict[str, float] = Field(default_factory=dict)
    topic_boost: dict[str, float] = Field(default_factory=dict)

    target_length: str = "any"
    length_pref: float = 0.0


def default_weights() -> Weights:
    """Neutral baseline used in phase-3 default mode (before priors land)."""
    return Weights()


def exploration_weights() -> Weights:
    """Used inside the default-mode blend; rewards novelty and quality
    without committing strongly to any topic/tone."""
    return Weights(
        feed_trust=0.5,
        depth=0.2,
        novelty=0.8,
        quality=0.8,
        recency=1.0,
        half_life=36.0,
    )


def blend_weights(a: Weights, b: Weights, alpha: float) -> Weights:
    """Blend two weights as `alpha*a + (1-alpha)*b` for the scalar fields;
    union of dicts for tone/topic (weighted linear combo on overlapping keys)."""
    def lerp(x: float, y: float) -> float:
        return alpha * x + (1.0 - alpha) * y

    def merge(da: dict[str, float], db: dict[str, float]) -> dict[str, float]:
        keys = set(da) | set(db)
        return {k: lerp(da.get(k, 0.0), db.get(k, 0.0)) for k in keys}

    return Weights(
        feed_trust=lerp(a.feed_trust, b.feed_trust),
        depth=lerp(a.depth, b.depth),
        novelty=lerp(a.novelty, b.novelty),
        quality=lerp(a.quality, b.quality),
        recency=lerp(a.recency, b.recency),
        half_life=lerp(a.half_life, b.half_life),
        tone=merge(a.tone, b.tone),
        topic_boost=merge(a.topic_boost, b.topic_boost),
        target_length=a.target_length if a.target_length != "any" else b.target_length,
        length_pref=lerp(a.length_pref, b.length_pref),
    )


# ---- Length match ---------------------------------------------------------

def length_match(reading_minutes: int, target: str) -> float:
    """Bucket-style match. Returns 0 when target='any'."""
    if target == "any":
        return 0.0
    m = max(0, int(reading_minutes))
    if target == "short":
        # peak at 1-5 min, taper to 0 at 12 min
        return max(0.0, min(1.0, (12 - m) / 12.0)) if m <= 12 else 0.0
    if target == "medium":
        # peak at 5-15 min, taper either side
        if 5 <= m <= 15:
            return 1.0
        if m < 5:
            return m / 5.0
        return max(0.0, (25 - m) / 10.0)
    if target == "long":
        # ramp from 10 -> 25 minutes, plateau at 1.0 above 25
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


def recency_decay(published_at: datetime | None, now: datetime, half_life_hours: float) -> float:
    if published_at is None:
        return 0.0
    age_hours = max(0.0, (now - published_at).total_seconds() / 3600.0)
    return math.exp(-age_hours / max(1.0, half_life_hours))


def score(
    item: FeatureView,
    weights: Weights,
    *,
    now: datetime,
    epsilon: float = 0.0,
    rng: random.Random | None = None,
) -> float:
    """Linear scoring exactly as documented in spec.md."""
    s = 0.0
    s += weights.feed_trust * item.feed_trust
    s += weights.depth * item.depth
    s += weights.novelty * item.novelty
    s += weights.quality * item.quality
    s += weights.recency * recency_decay(item.published_at, now, weights.half_life)

    for tone in VALID_TONES:
        s += weights.tone.get(tone, 0.0) * item.tone_scores.get(tone, 0.0)

    item_topics = set(item.topics)
    for topic, w in weights.topic_boost.items():
        if topic in item_topics:
            s += w

    s += weights.length_pref * length_match(item.reading_minutes, weights.target_length)

    if epsilon > 0:
        r = rng.random() if rng is not None else random.random()
        s += epsilon * r
    return s


def rank(
    items: Iterable[FeatureView],
    weights: Weights,
    *,
    now: datetime,
    epsilon: float = 0.0,
    rng: random.Random | None = None,
    k: int | None = None,
) -> list[str]:
    """Return item_ids sorted by descending score, optionally truncated."""
    rng = rng or random.Random()
    scored = [(score(it, weights, now=now, epsilon=epsilon, rng=rng), it.item_id) for it in items]
    scored.sort(key=lambda x: x[0], reverse=True)
    ids = [iid for _, iid in scored]
    return ids if k is None else ids[:k]
