"""Eligible-pool selection + ranking. Shared between the worker's nightly
queue build and any future on-demand recomputation."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from .feeds_cache import registry
from .models import Action, DailyQueue, Item, ItemFeatures
from .ranking import FeatureView, Weights, rank

QUEUE_SIZE = 50
RECENT_DAYS = 14
SKIP_SUPPRESS_DAYS = 7


def _suppressed_item_ids(db: Session, now: datetime) -> set[str]:
    cutoff = now - timedelta(days=SKIP_SUPPRESS_DAYS)
    rows = db.execute(
        select(Action.item_id).where(
            Action.action == "skip",
            Action.acted_at >= cutoff,
        )
    ).all()
    return {r[0] for r in rows}


def _eligible_items(db: Session, now: datetime) -> list[tuple[Item, ItemFeatures]]:
    cutoff = now - timedelta(days=RECENT_DAYS)
    rows = db.execute(
        select(Item, ItemFeatures)
        .join(ItemFeatures, ItemFeatures.item_id == Item.id)
        .where(Item.status == "analyzed")
        .where((Item.published_at.is_(None)) | (Item.published_at >= cutoff))
    ).all()
    return [(it, ft) for (it, ft) in rows]


def _to_view(item: Item, ft: ItemFeatures) -> FeatureView:
    return FeatureView(
        item_id=item.id,
        feed_id=item.feed_id,
        feed_trust=registry.trust_for(item.feed_id),
        published_at=item.published_at,
        topics=list(ft.topics or []),
        depth=float(ft.depth),
        novelty=float(ft.novelty),
        quality=float(ft.quality),
        tone_scores={k: float(v) for k, v in (ft.tone_scores or {}).items()},
        reading_minutes=int(ft.reading_minutes),
        p_up=float(ft.p_up) if ft.p_up is not None else None,
    )


def build_queue(
    db: Session,
    weights: Weights,
    *,
    now: datetime | None = None,
) -> list[str]:
    """Return up-to-50 item_ids ranked by `weights`, with skip-suppression
    and the 14-day window applied."""
    now = now or datetime.now(UTC)
    suppressed = _suppressed_item_ids(db, now)
    pool = [
        _to_view(it, ft)
        for (it, ft) in _eligible_items(db, now)
        if it.id not in suppressed
    ]
    return rank(pool, weights, now=now, k=QUEUE_SIZE)


def write_daily_queue(
    db: Session,
    item_ids: list[str],
    *,
    now: datetime | None = None,
) -> DailyQueue:
    now = now or datetime.now(UTC)
    date_key = now.strftime("%Y-%m-%d")
    existing = db.get(DailyQueue, date_key)
    if existing is None:
        existing = DailyQueue(date=date_key, item_ids=item_ids, generated_at=now)
        db.add(existing)
    else:
        existing.item_ids = item_ids
        existing.generated_at = now
    db.flush()
    return existing
