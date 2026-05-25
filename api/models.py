"""SQLAlchemy models. All tables from spec.md.

SQLite is the backing store, so:
  * uuids are stored as TEXT (string form).
  * jsonb / arrays use SQLAlchemy's JSON type.
  * timestamps go through UTCDateTime: aware UTC in Python, stored as naive
    UTC strings (SQLite can't preserve tzinfo natively), reattached on read.
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import JSON, DateTime, ForeignKey, Index, Integer, Numeric, String, Text
from sqlalchemy.types import TypeDecorator
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def _uuid() -> str:
    return str(uuid.uuid4())


class UTCDateTime(TypeDecorator):
    """Always-aware UTC datetime. Stores as naive UTC in SQLite (which has
    no native tz support) and reattaches `UTC` on read."""

    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("UTCDateTime requires timezone-aware datetimes; got naive")
        return value.astimezone(UTC).replace(tzinfo=None)

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        return value.replace(tzinfo=UTC)


class Item(Base):
    __tablename__ = "items"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    url: Mapped[str] = mapped_column(String, unique=True, nullable=False)
    feed_id: Mapped[str] = mapped_column(String, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False, default="")
    rss_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    fetched_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=lambda: datetime.now(UTC))
    content_html: Mapped[str | None] = mapped_column(Text, nullable=True)
    content_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    word_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String, nullable=False, default="new")  # new|analyzed|failed

    features: Mapped["ItemFeatures | None"] = relationship(
        back_populates="item", uselist=False, cascade="all, delete-orphan"
    )

    __table_args__ = (
        Index("ix_items_status", "status"),
        Index("ix_items_published_at", "published_at"),
        Index("ix_items_feed_id", "feed_id"),
    )


class ItemFeatures(Base):
    __tablename__ = "item_features"

    item_id: Mapped[str] = mapped_column(
        String, ForeignKey("items.id", ondelete="CASCADE"), primary_key=True
    )
    summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    summary_source: Mapped[str] = mapped_column(String, nullable=False, default="llm")  # rss|llm
    topics: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    content_type: Mapped[str] = mapped_column(String, nullable=False, default="blog")
    reading_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    depth: Mapped[float] = mapped_column(Numeric, nullable=False, default=0.5)
    novelty: Mapped[float] = mapped_column(Numeric, nullable=False, default=0.5)
    quality: Mapped[float] = mapped_column(Numeric, nullable=False, default=0.5)
    tone_scores: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    dominant_tone: Mapped[str] = mapped_column(String, nullable=False, default="journalistic")
    model: Mapped[str] = mapped_column(String, nullable=False, default="")
    generated_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=lambda: datetime.now(UTC))

    item: Mapped[Item] = relationship(back_populates="features")


class Action(Base):
    __tablename__ = "actions"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    item_id: Mapped[str] = mapped_column(
        String, ForeignKey("items.id", ondelete="CASCADE"), nullable=False
    )
    action: Mapped[str] = mapped_column(String, nullable=False)  # up|down|skip
    prose: Mapped[str | None] = mapped_column(Text, nullable=True)
    session_id: Mapped[str | None] = mapped_column(String, nullable=True)
    acted_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=lambda: datetime.now(UTC))

    __table_args__ = (
        Index("ix_actions_item_id", "item_id"),
        Index("ix_actions_acted_at", "acted_at"),
        Index("ix_actions_action", "action"),
    )


class Session(Base):
    __tablename__ = "sessions"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    query: Mapped[str | None] = mapped_column(Text, nullable=True)
    weights: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    randomness: Mapped[float] = mapped_column(Numeric, nullable=False, default=0.0)
    profile_id: Mapped[str | None] = mapped_column(String, nullable=True)
    started_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=lambda: datetime.now(UTC))


class Profile(Base):
    __tablename__ = "profiles"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String, nullable=False, unique=True)
    query: Mapped[str | None] = mapped_column(Text, nullable=True)
    weights: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    randomness: Mapped[float] = mapped_column(Numeric, nullable=False, default=0.0)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=lambda: datetime.now(UTC))
    last_used_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)


class DailyQueue(Base):
    __tablename__ = "daily_queue"

    date: Mapped[str] = mapped_column(String, primary_key=True)  # ISO date yyyy-mm-dd
    session_id: Mapped[str | None] = mapped_column(String, nullable=True)
    item_ids: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    generated_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=lambda: datetime.now(UTC))


class PriorWeights(Base):
    __tablename__ = "prior_weights"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    weights: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    fitted_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=lambda: datetime.now(UTC))
    n_observations: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class SyncState(Base):
    """Tracks last successful Supabase push so re-runs are resumable."""
    __tablename__ = "sync_state"

    target: Mapped[str] = mapped_column(String, primary_key=True)  # 'actions', 'features', ...
    last_acted_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    last_synced_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=lambda: datetime.now(UTC))
