"""Session routes. Phase 2 returns a no-op session row;
phase 3 adds the real ranker + query→weights step."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session as DbSession

from ..auth import require_auth
from ..db import get_db
from ..models import Session as SessionRow
from ..schemas import SessionIn, SessionOut

router = APIRouter(prefix="/api/sessions", tags=["sessions"])


@router.post("", response_model=SessionOut)
def create_session(
    body: SessionIn,
    db: DbSession = Depends(get_db),
    _user: str = Depends(require_auth),
):
    """For phase 2 we just persist the row. The session is informational
    until the real ranker lands in phase 3."""
    row = SessionRow(
        query=body.query,
        weights=body.weights or {},
        randomness=body.randomness,
        profile_id=body.profile_id,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return SessionOut(
        id=row.id,
        query=row.query,
        weights=row.weights,
        randomness=float(row.randomness),
        profile_id=row.profile_id,
        started_at=row.started_at,
    )
