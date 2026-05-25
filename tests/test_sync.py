"""Tests for worker.sync. We don't have a real Supabase here, so we verify:

1. Sync is skipped (no crash, returns SyncResult.skipped=True) when
   credentials are absent.
2. sync_state updates correctly when a fake supabase client is injected.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from api.db import Base
from api.models import Action, Item
from worker import sync as sync_mod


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


def _seed(db, *, action_count: int, base_time: datetime):
    item = Item(
        url=f"https://example.com/{base_time.isoformat()}",
        feed_id="https://example.com/feed",
        title="t",
        published_at=base_time,
        word_count=10,
        status="analyzed",
    )
    db.add(item)
    db.flush()
    for i in range(action_count):
        db.add(Action(item_id=item.id, action="up", acted_at=base_time + timedelta(seconds=i)))
    db.flush()
    return item


def test_skipped_when_credentials_absent(db_session, monkeypatch):
    """With supabase_url='' supabase_enabled is False, sync is a no-op."""
    from api import config as cfg
    cfg._settings = None
    monkeypatch.setenv("SUPABASE_URL", "")
    monkeypatch.setenv("SUPABASE_KEY", "")

    _seed(db_session, action_count=3, base_time=datetime.now(UTC))
    result = sync_mod.push_actions(db_session)
    assert result.skipped is True
    assert result.pushed == 0


# ---- Fake Supabase client for the resumable-sync test ----

@dataclass
class _FakeChain:
    rows: list = field(default_factory=list)

    def upsert(self, payload, on_conflict=None):
        self.rows.extend(payload)
        return self

    def execute(self):
        return self


@dataclass
class _FakeClient:
    tables: dict = field(default_factory=dict)

    def table(self, name: str):
        return self.tables.setdefault(name, _FakeChain())


def test_resumable_sync(db_session, monkeypatch):
    """Two calls — second should only push rows acted_at after first."""
    from api import config as cfg
    cfg._settings = None
    monkeypatch.setenv("SUPABASE_URL", "https://x.supabase.invalid")
    monkeypatch.setenv("SUPABASE_KEY", "anon")

    fake = _FakeClient()
    monkeypatch.setattr(sync_mod, "_get_supabase_client", lambda: fake)

    base = datetime(2025, 1, 1, 12, 0, 0, tzinfo=UTC)
    _seed(db_session, action_count=3, base_time=base)

    r1 = sync_mod.push_actions(db_session)
    assert r1.pushed == 3

    # Add two more, later in time.
    later = base + timedelta(hours=1)
    _seed(db_session, action_count=2, base_time=later)

    r2 = sync_mod.push_actions(db_session)
    assert r2.pushed == 2
    # Fake client got 3 + 2 = 5 rows total.
    assert len(fake.tables["actions"].rows) == 5
