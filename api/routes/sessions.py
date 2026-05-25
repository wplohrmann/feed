"""Session routes. The on-demand ranker entrypoint."""
from __future__ import annotations

import random

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session as DbSession

from ..auth import require_auth
from ..db import get_db
from ..llm import query_to_weights
from ..models import Profile, Session as SessionRow
from ..queue_builder import build_queue, write_daily_queue
from ..ranking import Weights, blend_weights, default_weights, exploration_weights
from ..schemas import SessionIn, SessionOut

router = APIRouter(prefix="/api/sessions", tags=["sessions"])

# Spec: weights = 0.7 * prior_weights + 0.3 * exploration_weights
PRIOR_BLEND = 0.7


def _default_mode_weights(db: DbSession) -> Weights:
    """Default mode (no query, no profile): blend the latest fitted priors
    with exploration weights, falling back to the neutral baseline when
    priors haven't been fit yet."""
    # Inline import to avoid worker -> api -> worker cycles at import time.
    from worker.priors import latest_priors  # noqa: PLC0415

    row = latest_priors(db)
    if row is None:
        return default_weights()
    try:
        prior = Weights.model_validate(row.weights or {})
    except Exception:
        prior = default_weights()
    return blend_weights(prior, exploration_weights(), PRIOR_BLEND)


def _default_mode_reasoning(db: DbSession) -> str:
    from worker.priors import latest_priors  # noqa: PLC0415

    row = latest_priors(db)
    if row is None or row.n_observations < 1:
        return "Default mode — no priors fitted yet, using neutral baseline."
    return f"Default mode — using learned priors from {row.n_observations} action(s)."


def _resolve_weights(
    body: SessionIn, db: DbSession
) -> tuple[Weights, str | None, bool]:
    """Precedence: explicit weights override > profile > query > default-mode blend."""
    if body.weights is not None:
        try:
            return Weights.model_validate(body.weights), "Manual weights override.", False
        except Exception as e:  # noqa: BLE001
            raise HTTPException(status_code=400, detail=f"invalid weights: {e}") from e

    if body.profile_id:
        prof = db.get(Profile, body.profile_id)
        if prof is None:
            raise HTTPException(status_code=404, detail="profile not found")
        try:
            w = Weights.model_validate(prof.weights or {})
        except Exception:
            w = default_weights()
        return w, f"Loaded profile {prof.name!r}.", False

    if body.query:
        result = query_to_weights(body.query)
        return result.weights, result.reasoning, result.degraded

    return _default_mode_weights(db), _default_mode_reasoning(db), False


@router.post("", response_model=SessionOut)
def create_session(
    body: SessionIn,
    db: DbSession = Depends(get_db),
    _user: str = Depends(require_auth),
):
    weights, reasoning, degraded = _resolve_weights(body, db)

    row = SessionRow(
        query=body.query,
        weights=weights.model_dump(),
        randomness=body.randomness,
        profile_id=body.profile_id,
    )
    db.add(row)
    db.flush()

    rng = random.Random()
    item_ids = build_queue(db, weights, epsilon=body.randomness, rng=rng)
    write_daily_queue(db, item_ids, session_id=row.id)
    db.commit()
    db.refresh(row)

    return SessionOut(
        id=row.id,
        query=row.query,
        weights=row.weights,
        randomness=float(row.randomness),
        profile_id=row.profile_id,
        started_at=row.started_at,
        reasoning=reasoning,
        degraded=degraded,
        item_ids=item_ids,
    )
