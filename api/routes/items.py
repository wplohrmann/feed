"""Item-fetching routes."""
from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import require_auth
from ..db import get_db
from ..feeds_cache import registry
from ..models import DailyQueue, Item
from ..schemas import FeaturesOut, ItemCard, ItemDetail, TodayResponse

router = APIRouter(prefix="/api/items", tags=["items"])


def _item_card(item: Item) -> ItemCard:
    return ItemCard(
        id=item.id,
        url=item.url,
        feed_id=item.feed_id,
        feed_name=registry.name_for(item.feed_id),
        title=item.title,
        published_at=item.published_at,
        word_count=item.word_count,
        features=FeaturesOut.model_validate(item.features) if item.features else None,
    )


@router.get("/today", response_model=TodayResponse)
def get_today(db: Session = Depends(get_db), _user: str = Depends(require_auth)):
    date_key = datetime.now(UTC).strftime("%Y-%m-%d")
    queue = db.get(DailyQueue, date_key)
    if queue is None or not queue.item_ids:
        return TodayResponse(date=date_key, session_id=None, items=[])
    # Preserve queue ordering.
    items = db.execute(select(Item).where(Item.id.in_(queue.item_ids))).scalars().all()
    by_id = {it.id: it for it in items}
    ordered = [by_id[i] for i in queue.item_ids if i in by_id]
    return TodayResponse(
        date=queue.date,
        session_id=queue.session_id,
        items=[_item_card(it) for it in ordered],
    )


@router.get("/{item_id}", response_model=ItemDetail)
def get_item(item_id: str, db: Session = Depends(get_db), _user: str = Depends(require_auth)):
    item = db.get(Item, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="item not found")
    card = _item_card(item)
    return ItemDetail(
        **card.model_dump(),
        content_html=item.content_html,
        content_text=item.content_text,
        rss_summary=item.rss_summary,
    )
