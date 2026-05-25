"""Tests for api.queue_builder.build_queue (the shared ranker pipeline)."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from api.db import Base
from api.models import Action, Item, ItemFeatures
from api.queue_builder import QUEUE_SIZE, build_queue, write_daily_queue
from api.ranking import Weights, default_weights


@pytest.fixture
def db_session():
    engine = create_engine(
        "sqlite:///:memory:",
        future=True,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, future=True)
    s = Session()
    yield s
    s.close()


_n = [0]


def _make_item(s, *, published_at, status="analyzed", topics=None, depth=0.5, quality=0.5, novelty=0.5, reading_minutes=5, p_up=None):
    _n[0] += 1
    item = Item(
        url=f"https://example.com/{_n[0]}",
        feed_id="https://example.com/feed",
        title="t",
        published_at=published_at,
        word_count=100,
        status=status,
    )
    s.add(item)
    s.flush()
    if status == "analyzed":
        s.add(
            ItemFeatures(
                item_id=item.id,
                summary="s",
                summary_source="llm",
                topics=topics or ["x"],
                content_type="blog",
                reading_minutes=reading_minutes,
                depth=depth,
                novelty=novelty,
                quality=quality,
                tone_scores={"technical": 1.0},
                dominant_tone="technical",
                p_up=p_up,
                model="test",
            )
        )
    return item


def test_default_weights_prefer_recency_and_quality(db_session):
    now = datetime.now(UTC)
    fresh_hq = _make_item(db_session, published_at=now - timedelta(hours=1), quality=1.0)
    stale_lq = _make_item(db_session, published_at=now - timedelta(hours=20), quality=0.1)
    db_session.flush()
    out = build_queue(db_session, default_weights(), now=now)
    assert out[0] == fresh_hq.id
    assert stale_lq.id in out


def test_excludes_old_items(db_session):
    now = datetime.now(UTC)
    _make_item(db_session, published_at=now - timedelta(days=30))
    in_window = _make_item(db_session, published_at=now - timedelta(days=2))
    db_session.flush()
    out = build_queue(db_session, default_weights(), now=now)
    assert in_window.id in out
    assert len(out) == 1


def test_skip_suppression(db_session):
    now = datetime.now(UTC)
    a = _make_item(db_session, published_at=now - timedelta(hours=2))
    db_session.add(Action(item_id=a.id, action="skip", acted_at=now - timedelta(days=2)))
    db_session.flush()
    out = build_queue(db_session, default_weights(), now=now)
    assert a.id not in out


def test_excludes_unanalyzed(db_session):
    now = datetime.now(UTC)
    _make_item(db_session, published_at=now - timedelta(hours=1), status="new")
    _make_item(db_session, published_at=now - timedelta(hours=1), status="failed")
    db_session.flush()
    assert build_queue(db_session, default_weights(), now=now) == []


def test_caps_at_queue_size(db_session):
    now = datetime.now(UTC)
    for i in range(QUEUE_SIZE + 10):
        _make_item(db_session, published_at=now - timedelta(hours=i))
    db_session.flush()
    out = build_queue(db_session, default_weights(), now=now)
    assert len(out) == QUEUE_SIZE


def test_topic_boost_reorders(db_session):
    now = datetime.now(UTC)
    phil = _make_item(db_session, published_at=now - timedelta(hours=2), topics=["philosophy"])
    other = _make_item(db_session, published_at=now - timedelta(hours=1), topics=["sports"])
    db_session.flush()
    w = Weights(topic_boost={"philosophy": 5.0})
    out = build_queue(db_session, w, now=now)
    assert out[0] == phil.id
    assert other.id in out


def test_write_daily_queue_overwrites(db_session):
    now = datetime.now(UTC)
    write_daily_queue(db_session, ["x", "y"], now=now)
    q = write_daily_queue(db_session, ["a", "b", "c"], now=now)
    assert q.item_ids == ["a", "b", "c"]


def test_p_up_weight_reorders_when_scored(db_session):
    """With w.p_up > 0, the higher-p_up item should outrank an equivalent one
    with no p_up. Items without p_up contribute 0 from this term."""
    now = datetime.now(UTC)
    high = _make_item(db_session, published_at=now - timedelta(hours=1), p_up=0.9)
    null = _make_item(db_session, published_at=now - timedelta(hours=1), p_up=None)
    db_session.flush()
    w = Weights(p_up=5.0, feed_trust=0.0, quality=0.0, recency=0.0)
    out = build_queue(db_session, w, now=now)
    assert out[0] == high.id
    assert null.id in out
