"""Action recording routes."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import require_auth
from ..db import get_db
from ..models import Action, Item
from ..schemas import ActionIn, ActionOut

router = APIRouter(prefix="/api/actions", tags=["actions"])

VALID_ACTIONS = {"up", "down", "skip"}


@router.post("", response_model=ActionOut)
def create_action(
    body: ActionIn,
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
):
    if body.action not in VALID_ACTIONS:
        raise HTTPException(status_code=400, detail=f"action must be one of {sorted(VALID_ACTIONS)}")
    if db.get(Item, body.item_id) is None:
        raise HTTPException(status_code=404, detail="item not found")
    action = Action(
        item_id=body.item_id,
        action=body.action,
        prose=body.prose,
        session_id=body.session_id,
    )
    db.add(action)
    db.commit()
    db.refresh(action)
    return action


@router.get("", response_model=list[ActionOut])
def list_actions(
    item_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
    _user: str = Depends(require_auth),
):
    stmt = select(Action).order_by(Action.acted_at.desc())
    if item_id:
        stmt = stmt.where(Action.item_id == item_id)
    return list(db.execute(stmt).scalars().all())
