"""Test the trivial recency-only queue generator (phase 1)."""
from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from api.db import Base
from api.models import Action, Item, ItemFeatures
from worker.queue import QUEUE_SIZE, generate_daily_queue


@pytest.fixture
def db_session():
    eng = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(eng)
    Session = sessionmaker(bind=eng, future=True)
    s = Session()
    yield s
    s.close()


_counter = [0]


def _make_item(s, *, published_at, status="analyzed", url=None):
    _counter[0] += 1
    item = Item(
        url=url or f"https://example.com/{_counter[0]}-{published_at.isoformat()}",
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
                topics=["x"],
                content_type="blog",
                reading_minutes=1,
                depth=0.5,
                novelty=0.5,
                quality=0.5,
                tone_scores={"journalistic": 1.0},
                dominant_tone="journalistic",
                model="test",
            )
        )
    return item


def test_recency_order(db_session):
    now = datetime.utcnow()
    a = _make_item(db_session, published_at=now - timedelta(hours=1))
    b = _make_item(db_session, published_at=now - timedelta(hours=10))
    c = _make_item(db_session, published_at=now - timedelta(hours=24))
    db_session.flush()
    queue = generate_daily_queue(db_session, today=now)
    assert queue.item_ids[:3] == [a.id, b.id, c.id]


def test_excludes_old_items(db_session):
    now = datetime.utcnow()
    fresh = _make_item(db_session, published_at=now - timedelta(days=1))
    stale = _make_item(db_session, published_at=now - timedelta(days=30))
    db_session.flush()
    queue = generate_daily_queue(db_session, today=now)
    assert fresh.id in queue.item_ids
    assert stale.id not in queue.item_ids


def test_excludes_skipped_within_7_days(db_session):
    now = datetime.utcnow()
    item = _make_item(db_session, published_at=now - timedelta(hours=2))
    db_session.add(Action(item_id=item.id, action="skip", acted_at=now - timedelta(days=2)))
    db_session.flush()
    queue = generate_daily_queue(db_session, today=now)
    assert item.id not in queue.item_ids


def test_excludes_unanalyzed(db_session):
    now = datetime.utcnow()
    _make_item(db_session, published_at=now - timedelta(hours=1), status="new")
    _make_item(db_session, published_at=now - timedelta(hours=1), status="failed")
    db_session.flush()
    queue = generate_daily_queue(db_session, today=now)
    assert queue.item_ids == []


def test_caps_at_queue_size(db_session):
    now = datetime.utcnow()
    for i in range(QUEUE_SIZE + 10):
        _make_item(
            db_session,
            published_at=now - timedelta(hours=i),
            url=f"https://example.com/i/{i}",
        )
    db_session.flush()
    queue = generate_daily_queue(db_session, today=now)
    assert len(queue.item_ids) == QUEUE_SIZE
