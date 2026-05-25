"""Property-style tests for api.ranking."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

from hypothesis import given, strategies as st

from api.ranking import FeatureView, Weights, length_match, rank, recency_decay, score


def _view(**kwargs) -> FeatureView:
    base = dict(
        item_id=kwargs.pop("item_id", "x"),
        feed_id="f",
        feed_trust=0.5,
        published_at=kwargs.pop("published_at", datetime.now(UTC)),
        topics=kwargs.pop("topics", []),
        depth=kwargs.pop("depth", 0.5),
        novelty=kwargs.pop("novelty", 0.5),
        quality=kwargs.pop("quality", 0.5),
        tone_scores=kwargs.pop("tone_scores", {}),
        reading_minutes=kwargs.pop("reading_minutes", 5),
        p_up=kwargs.pop("p_up", None),
    )
    base.update(kwargs)
    return FeatureView(**base)


def test_recency_decay_monotone():
    now = datetime.now(UTC)
    fresher = now - timedelta(hours=1)
    older = now - timedelta(hours=10)
    assert recency_decay(fresher, now, 24) > recency_decay(older, now, 24)


def test_length_match_buckets():
    assert length_match(2, "short") > length_match(10, "short")
    assert length_match(30, "long") > length_match(5, "long")
    assert length_match(1, "any") == 0.0
    assert length_match(60, "any") == 0.0


def test_depth_weight_monotonic_for_positive_depth():
    now = datetime.now(UTC)
    item = _view(depth=0.8)
    s_low = score(item, Weights(depth=0.0), now=now)
    s_high = score(item, Weights(depth=2.0), now=now)
    assert s_high > s_low


def test_topic_boost_applied():
    now = datetime.now(UTC)
    item = _view(topics=["philosophy"])
    w = Weights(topic_boost={"philosophy": 3.0})
    s = score(item, w, now=now)
    s0 = score(item, Weights(), now=now)
    assert s == s0 + 3.0


def test_tone_weighted_by_score():
    now = datetime.now(UTC)
    technical_item = _view(tone_scores={"technical": 1.0})
    other_item = _view(tone_scores={"casual": 1.0})
    w = Weights(tone={"technical": 1.0})
    assert score(technical_item, w, now=now) > score(other_item, w, now=now)


def test_p_up_contributes_only_when_present():
    """Items without a p_up value should not be affected by w.p_up."""
    now = datetime.now(UTC)
    null_item = _view(p_up=None)
    scored_item = _view(p_up=0.9)
    w = Weights(p_up=2.0)
    s_null_base = score(null_item, Weights(p_up=0.0), now=now)
    s_null = score(null_item, w, now=now)
    s_scored_base = score(scored_item, Weights(p_up=0.0), now=now)
    s_scored = score(scored_item, w, now=now)
    assert s_null == s_null_base                       # NULL p_up: no contribution
    assert s_scored == s_scored_base + 2.0 * 0.9        # present: exact linear addition


def test_p_up_default_weight_is_zero():
    """w.p_up defaults to 0 so the learned model is off until opted in."""
    now = datetime.now(UTC)
    item_high = _view(p_up=0.99)
    item_low = _view(p_up=0.01)
    s_high = score(item_high, Weights(), now=now)
    s_low = score(item_low, Weights(), now=now)
    assert s_high == s_low


def test_rank_preserves_ids_and_respects_k():
    now = datetime.now(UTC)
    items = [_view(item_id=str(i), depth=i / 10.0) for i in range(10)]
    w = Weights(depth=1.0)
    out = rank(items, w, now=now, k=3)
    assert out == ["9", "8", "7"]
    out_all = rank(items, w, now=now)
    assert len(out_all) == 10


@given(depth=st.floats(min_value=0.0, max_value=1.0), w=st.floats(min_value=0.0, max_value=5.0))
def test_property_depth_monotonic_in_weight(depth: float, w: float):
    """For an item with non-negative depth, increasing w.depth never decreases the score."""
    now = datetime.now(UTC)
    item = _view(depth=depth)
    s_low = score(item, Weights(depth=0.0), now=now)
    s_high = score(item, Weights(depth=w), now=now)
    assert s_high >= s_low - 1e-9
