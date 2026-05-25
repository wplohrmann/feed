"""Weights routes — the single saved ranker weights vector.

GET returns the saved weights (or neutral defaults if nothing's been saved
yet) plus the union of topics seen in the library, so the SPA can render
one slider per topic. POST upserts the saved row.

Saving does not regenerate today's queue. The worker re-reads this row on
its next nightly run.
"""
from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import require_auth
from ..db import get_db
from ..models import ItemFeatures, UserWeights
from ..ranking import Weights, default_weights
from ..schemas import WeightsIn, WeightsOut

router = APIRouter(prefix="/api/weights", tags=["weights"])


def _load_weights(db: Session) -> tuple[Weights, datetime | None]:
    row = db.get(UserWeights, 1)
    if row is None:
        return default_weights(), None
    try:
        return Weights.model_validate(row.weights or {}), row.updated_at
    except ValidationError:
        return default_weights(), row.updated_at


def _available_topics(db: Session) -> list[str]:
    """Union of every topic the worker has ever assigned to an analyzed
    item. Used to populate the topic-weight rows in the panel."""
    rows = db.execute(select(ItemFeatures.topics)).all()
    seen: set[str] = set()
    for (topics,) in rows:
        for t in topics or []:
            if isinstance(t, str) and t:
                seen.add(t)
    return sorted(seen)


@router.get("", response_model=WeightsOut)
def get_weights(db: Session = Depends(get_db), _user: str = Depends(require_auth)):
    weights, updated_at = _load_weights(db)
    return WeightsOut(
        weights=weights.model_dump(),
        available_topics=_available_topics(db),
        updated_at=updated_at,
    )


@router.post("", response_model=WeightsOut)
def save_weights(
    body: WeightsIn,
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
):
    try:
        weights = Weights.model_validate(body.weights)
    except ValidationError as e:
        raise HTTPException(status_code=400, detail=f"invalid weights: {e}") from e

    now = datetime.now(UTC)
    row = db.get(UserWeights, 1)
    if row is None:
        row = UserWeights(id=1, weights=weights.model_dump(), updated_at=now)
        db.add(row)
    else:
        row.weights = weights.model_dump()
        row.updated_at = now
    db.commit()

    return WeightsOut(
        weights=weights.model_dump(),
        available_topics=_available_topics(db),
        updated_at=now,
    )
