"""Push local actions (and optionally item_features) to Supabase.

The worker calls push_actions() at the start of every run. It's
resumable via the local sync_state row keyed on `target` so a midway
failure doesn't re-push the world.

When SUPABASE_URL / SUPABASE_KEY are unset, sync is a no-op and we log
a one-line note. Daytime app behaviour is unaffected by absence of
Supabase.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from api.config import get_settings
from api.models import Action, ItemFeatures, SyncState

log = logging.getLogger(__name__)


@dataclass
class SyncResult:
    target: str
    pushed: int
    last_acted_at: datetime | None
    skipped: bool = False
    reason: str | None = None


def _get_supabase_client():
    settings = get_settings()
    if not settings.supabase_enabled:
        return None
    from supabase import create_client  # imported lazily

    return create_client(settings.supabase_url, settings.supabase_key)


def _last_synced(db: Session, target: str) -> datetime | None:
    row = db.get(SyncState, target)
    return row.last_acted_at if row else None


def _set_last_synced(db: Session, target: str, when: datetime) -> None:
    row = db.get(SyncState, target)
    if row is None:
        row = SyncState(target=target, last_acted_at=when, last_synced_at=datetime.now(UTC))
        db.add(row)
    else:
        row.last_acted_at = when
        row.last_synced_at = datetime.now(UTC)
    db.flush()


def _serialize_action(a: Action) -> dict[str, Any]:
    return {
        "id": a.id,
        "item_id": a.item_id,
        "action": a.action,
        "prose": a.prose,
        "acted_at": a.acted_at.isoformat(),
    }


def _serialize_features(f: ItemFeatures) -> dict[str, Any]:
    return {
        "item_id": f.item_id,
        "summary": f.summary,
        "summary_source": f.summary_source,
        "topics": list(f.topics or []),
        "content_type": f.content_type,
        "reading_minutes": int(f.reading_minutes),
        "depth": float(f.depth),
        "novelty": float(f.novelty),
        "quality": float(f.quality),
        "tone_scores": dict(f.tone_scores or {}),
        "dominant_tone": f.dominant_tone,
        "p_up": float(f.p_up) if f.p_up is not None else None,
        "model": f.model,
        "generated_at": f.generated_at.isoformat(),
    }


def push_actions(db: Session, *, batch_size: int = 500) -> SyncResult:
    client = _get_supabase_client()
    if client is None:
        return SyncResult(
            target="actions",
            pushed=0,
            last_acted_at=None,
            skipped=True,
            reason="Supabase credentials not set",
        )

    last = _last_synced(db, "actions")
    stmt = select(Action).order_by(Action.acted_at)
    if last is not None:
        stmt = stmt.where(Action.acted_at > last)

    rows = list(db.execute(stmt).scalars().all())
    if not rows:
        return SyncResult(target="actions", pushed=0, last_acted_at=last)

    pushed = 0
    max_acted_at = last
    for i in range(0, len(rows), batch_size):
        batch = rows[i : i + batch_size]
        payload = [_serialize_action(a) for a in batch]
        client.table("actions").upsert(payload, on_conflict="id").execute()
        pushed += len(batch)
        batch_max = max(a.acted_at for a in batch)
        if max_acted_at is None or batch_max > max_acted_at:
            max_acted_at = batch_max

    if max_acted_at is not None:
        _set_last_synced(db, "actions", max_acted_at)

    log.info("Supabase: pushed %d actions", pushed)
    return SyncResult(target="actions", pushed=pushed, last_acted_at=max_acted_at)


def push_features(db: Session, *, batch_size: int = 200) -> SyncResult:
    """Optional: push item_features so off-laptop analysis (notebooks) is
    possible. Less critical than actions; we just push everything not
    already there (Supabase upsert handles dedup)."""
    client = _get_supabase_client()
    if client is None:
        return SyncResult(
            target="item_features",
            pushed=0,
            last_acted_at=None,
            skipped=True,
            reason="Supabase credentials not set",
        )

    last = _last_synced(db, "item_features")
    stmt = select(ItemFeatures).order_by(ItemFeatures.generated_at)
    if last is not None:
        stmt = stmt.where(ItemFeatures.generated_at > last)

    rows = list(db.execute(stmt).scalars().all())
    if not rows:
        return SyncResult(target="item_features", pushed=0, last_acted_at=last)

    pushed = 0
    max_gen = last
    for i in range(0, len(rows), batch_size):
        batch = rows[i : i + batch_size]
        payload = [_serialize_features(f) for f in batch]
        client.table("item_features").upsert(payload, on_conflict="item_id").execute()
        pushed += len(batch)
        batch_max = max(f.generated_at for f in batch)
        if max_gen is None or batch_max > max_gen:
            max_gen = batch_max

    if max_gen is not None:
        _set_last_synced(db, "item_features", max_gen)

    log.info("Supabase: pushed %d item_features", pushed)
    return SyncResult(target="item_features", pushed=pushed, last_acted_at=max_gen)
