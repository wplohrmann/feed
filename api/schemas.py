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
    p_up: float | None = None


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
    items: list[ItemCard]


class ActionIn(BaseModel):
    item_id: str
    action: str  # up | down | skip
    prose: str | None = None


class ActionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    item_id: str
    action: str
    prose: str | None
    acted_at: datetime


class WeightsIn(BaseModel):
    """Body of POST /api/weights. Schema mirrors api.ranking.Weights but
    accepts a plain dict so the panel can submit partial updates."""
    model_config = ConfigDict(extra="ignore")

    weights: dict


class WeightsOut(BaseModel):
    weights: dict
    available_topics: list[str]
    updated_at: datetime | None = None
