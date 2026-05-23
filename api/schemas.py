"""Pydantic response/request schemas for the API."""
from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict


class FeaturesOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    summary: str
    summary_source: str
    topics: list[str]
    content_type: str
    reading_minutes: int
    depth: float
    novelty: float
    quality: float
    tone_scores: dict[str, float]
    dominant_tone: str


class ItemCard(BaseModel):
    """Slim per-card payload returned by GET /api/items/today."""

    id: str
    url: str
    feed_id: str
    feed_name: str
    title: str
    published_at: datetime | None
    word_count: int
    features: FeaturesOut | None


class ItemDetail(ItemCard):
    """Full payload for the reader view."""

    content_html: str | None
    content_text: str | None
    rss_summary: str | None


class TodayResponse(BaseModel):
    date: str
    session_id: str | None
    items: list[ItemCard]


class ActionIn(BaseModel):
    item_id: str
    action: str  # up | down | skip
    prose: str | None = None
    session_id: str | None = None


class ActionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    item_id: str
    action: str
    prose: str | None
    session_id: str | None
    acted_at: datetime


class SessionIn(BaseModel):
    query: str | None = None
    randomness: float = 0.0
    profile_id: str | None = None
    weights: dict | None = None  # phase-3 override


class SessionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    query: str | None
    weights: dict
    randomness: float
    profile_id: str | None
    started_at: datetime
    reasoning: str | None = None
    degraded: bool = False
    item_ids: list[str] = []
