"""Daily-queue generation. Phase 1 is intentionally trivial — recency only —
because the real ranker arrives in phase 3."""
from __future__ import annotations

import math
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from api.models import Action, DailyQueue, Item, ItemFeatures

QUEUE_SIZE = 50
RECENT_DAYS = 14
SKIP_SUPPRESS_DAYS = 7


def _recency_score(published_at: datetime | None, now: datetime, half_life_hours: float = 24.0) -> float:
    """Exponential decay on age in hours. Items with no timestamp get the
    minimum score."""
    if published_at is None:
        return 0.0
    age_seconds = (now - published_at).total_seconds()
    age_hours = max(0.0, age_seconds / 3600.0)
    return math.exp(-age_hours / max(1.0, half_life_hours))


def _suppressed_item_ids(db: Session, now: datetime) -> set[str]:
    """Items skipped within the last 7 days are dropped from the queue."""
    cutoff = now.timestamp() - SKIP_SUPPRESS_DAYS * 86400
    cutoff_dt = datetime.fromtimestamp(cutoff, tz=UTC).replace(tzinfo=None)
    rows = db.execute(
        select(Action.item_id).where(
            Action.action == "skip",
            Action.acted_at >= cutoff_dt,
        )
    ).all()
    return {r[0] for r in rows}


def generate_daily_queue(
    db: Session,
    *,
    today: datetime | None = None,
    session_id: str | None = None,
) -> DailyQueue:
    """Generate (or overwrite) today's queue using a recency-only ranker."""
    now = (today or datetime.utcnow())
    cutoff_dt = now.replace(microsecond=0) - _td_days(RECENT_DAYS)

    suppressed = _suppressed_item_ids(db, now)

    rows = db.execute(
        select(Item)
        .join(ItemFeatures, ItemFeatures.item_id == Item.id)
        .where(Item.status == "analyzed")
        .where((Item.published_at.is_(None)) | (Item.published_at >= cutoff_dt))
    ).scalars().all()

    eligible = [it for it in rows if it.id not in suppressed]
    eligible.sort(key=lambda it: _recency_score(it.published_at, now), reverse=True)
    chosen = [it.id for it in eligible[:QUEUE_SIZE]]

    date_key = now.strftime("%Y-%m-%d")
    existing = db.get(DailyQueue, date_key)
    if existing is None:
        existing = DailyQueue(date=date_key, session_id=session_id, item_ids=chosen, generated_at=now)
        db.add(existing)
    else:
        existing.session_id = session_id
        existing.item_ids = chosen
        existing.generated_at = now
    db.flush()
    return existing


def _td_days(n: int):
    from datetime import timedelta
    return timedelta(days=n)
