"""Tests for worker.priors: fit_priors + predict_p_up."""
from __future__ import annotations

from datetime import UTC, datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from api.db import Base
from api.models import Action, Item, ItemFeatures
from worker.priors import (
    MIN_OBSERVATIONS,
    fit_priors,
    latest_priors,
    predict_p_up,
    write_priors,
)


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


def _add(db, *, action, depth=0.5, quality=0.5, novelty=0.5, topics=None, dominant_tone="journalistic", reading_minutes=5):
    _n[0] += 1
    item = Item(
        url=f"https://example.com/{_n[0]}",
        feed_id="https://example.com/feed",
        title="t",
        published_at=datetime.now(UTC),
        word_count=100,
        status="analyzed",
    )
    db.add(item)
    db.flush()
    db.add(
        ItemFeatures(
            item_id=item.id,
            summary="s",
            summary_source="llm",
            topics=topics or [],
            content_type="blog",
            reading_minutes=reading_minutes,
            depth=depth,
            novelty=novelty,
            quality=quality,
            tone_scores={dominant_tone: 1.0},
            dominant_tone=dominant_tone,
            model="test",
        )
    )
    db.add(Action(item_id=item.id, action=action, acted_at=datetime.now(UTC)))
    db.flush()
    return item


def _features(db, item_id) -> ItemFeatures:
    return db.get(ItemFeatures, item_id)


def test_unfit_when_too_few_obs(db_session):
    for i in range(MIN_OBSERVATIONS - 1):
        _add(db_session, action="up" if i % 2 == 0 else "down")
    fitted = fit_priors(db_session)
    assert fitted.n_observations < MIN_OBSERVATIONS
    assert not fitted.is_fit
    assert fitted.feature_names == []


def test_unfit_with_one_class(db_session):
    for _ in range(MIN_OBSERVATIONS + 2):
        _add(db_session, action="up")
    fitted = fit_priors(db_session)
    assert not fitted.is_fit


def test_fit_picks_up_topic_signal(db_session):
    for _ in range(8):
        _add(db_session, action="up", topics=["philosophy"], dominant_tone="philosophical", depth=0.9, quality=0.9)
    for _ in range(8):
        _add(db_session, action="down", topics=["sports"], dominant_tone="casual", depth=0.1, quality=0.3)

    fitted = fit_priors(db_session)
    assert fitted.is_fit
    assert fitted.n_observations == 16
    assert "topic_philosophy" in fitted.coefficients
    # Philosophy was upvoted; sports downvoted.
    assert fitted.coefficients["topic_philosophy"] > 0
    assert fitted.coefficients.get("topic_sports", 0.0) < fitted.coefficients["topic_philosophy"]


def test_skip_actions_excluded(db_session):
    """Skip rows must not be included in the fit (neutral signal per spec)."""
    for _ in range(20):
        _add(db_session, action="skip", topics=["weird"])
    for i in range(8):
        _add(db_session, action="up" if i % 2 == 0 else "down", topics=["normal"])
    fitted = fit_priors(db_session)
    assert fitted.n_observations == 8
    assert "topic_weird" not in fitted.coefficients


def test_write_and_latest_priors(db_session):
    for i in range(8):
        _add(db_session, action="up" if i % 2 == 0 else "down")
    fitted = fit_priors(db_session)
    write_priors(db_session, fitted)
    db_session.flush()
    row = latest_priors(db_session)
    assert row is not None
    assert row.n_observations == 8


def test_predict_p_up_returns_none_for_unfit_model(db_session):
    item = _add(db_session, action="up")
    fitted = fit_priors(db_session)  # only 1 obs -> empty model
    row = write_priors(db_session, fitted)
    db_session.flush()
    p = predict_p_up(_features(db_session, item.id), row)
    assert p is None


def test_predict_p_up_in_unit_interval(db_session):
    # Build a fittable dataset, then predict on a representative item.
    for _ in range(8):
        _add(db_session, action="up", topics=["philosophy"], dominant_tone="philosophical", depth=0.9, quality=0.9)
    for _ in range(8):
        _add(db_session, action="down", topics=["sports"], dominant_tone="casual", depth=0.1, quality=0.3)
    fitted = fit_priors(db_session)
    row = write_priors(db_session, fitted)
    db_session.flush()

    # Item the model should think is high-p_up: philosophy + philosophical + deep.
    target = _add(
        db_session,
        action="up",  # action presence is irrelevant to predict
        topics=["philosophy"],
        dominant_tone="philosophical",
        depth=0.9,
        quality=0.9,
    )
    p = predict_p_up(_features(db_session, target.id), row)
    assert p is not None
    assert 0.0 <= p <= 1.0
    assert p > 0.5  # leans positive given training signal


def test_predict_p_up_deterministic(db_session):
    for _ in range(8):
        _add(db_session, action="up", topics=["philosophy"], dominant_tone="philosophical")
    for _ in range(8):
        _add(db_session, action="down", topics=["sports"], dominant_tone="casual")
    fitted = fit_priors(db_session)
    row = write_priors(db_session, fitted)
    db_session.flush()
    item = _add(db_session, action="up", topics=["philosophy"], dominant_tone="philosophical")
    p1 = predict_p_up(_features(db_session, item.id), row)
    p2 = predict_p_up(_features(db_session, item.id), row)
    assert p1 == p2
