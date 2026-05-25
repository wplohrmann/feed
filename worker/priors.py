"""Logistic regression over action history to produce a Weights dict.

The contract is the seam described in spec.md: a function from history to
the same Weights schema the ranker already expects. Swap in a fancier
model later without touching anything else.
"""
from __future__ import annotations

import logging
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.models import Action, ItemFeatures, PriorWeights
from api.ranking import VALID_TONES, Weights, default_weights

log = logging.getLogger(__name__)

# How many topic columns to one-hot encode. Keeps the model from
# overfitting on tail tags with ~1 example.
TOP_N_TOPICS = 15
MIN_OBSERVATIONS = 8  # below this, return default weights


@dataclass
class FittedPriors:
    weights: Weights
    n_observations: int
    fitted_at: datetime


def _load_dataframe(db: Session) -> pd.DataFrame:
    """Join up/down actions with item_features for the fit."""
    rows = db.execute(
        select(
            Action.item_id,
            Action.action,
            Action.acted_at,
            ItemFeatures.depth,
            ItemFeatures.novelty,
            ItemFeatures.quality,
            ItemFeatures.reading_minutes,
            ItemFeatures.dominant_tone,
            ItemFeatures.topics,
            ItemFeatures.tone_scores,
        )
        .join(ItemFeatures, ItemFeatures.item_id == Action.item_id)
        .where(Action.action.in_(["up", "down"]))
    ).all()

    if not rows:
        return pd.DataFrame()

    return pd.DataFrame(
        [
            dict(
                item_id=r.item_id,
                action=r.action,
                acted_at=r.acted_at,
                depth=float(r.depth or 0.0),
                novelty=float(r.novelty or 0.0),
                quality=float(r.quality or 0.0),
                reading_minutes=int(r.reading_minutes or 1),
                dominant_tone=r.dominant_tone or "journalistic",
                topics=list(r.topics or []),
                tone_scores={k: float(v) for k, v in (r.tone_scores or {}).items()},
            )
            for r in rows
        ]
    )


def _bucket_minutes(m: int) -> str:
    if m < 5:
        return "short"
    if m < 20:
        return "medium"
    return "long"


def _top_topics(df: pd.DataFrame, k: int) -> list[str]:
    counter: Counter[str] = Counter()
    for row in df["topics"]:
        for t in row:
            counter[t] += 1
    return [t for t, _ in counter.most_common(k)]


def _build_features(df: pd.DataFrame, top_topics: list[str]):
    """Return (X, y, feature_names). y=1 for up, 0 for down."""
    n = len(df)
    feature_names: list[str] = []
    cols: list[np.ndarray] = []

    # Continuous features
    for name in ("depth", "novelty", "quality"):
        feature_names.append(name)
        cols.append(df[name].astype(float).to_numpy().reshape(n, 1))

    # Length buckets
    buckets = df["reading_minutes"].apply(_bucket_minutes)
    for b in ("short", "medium", "long"):
        feature_names.append(f"length_{b}")
        cols.append((buckets == b).astype(float).to_numpy().reshape(n, 1))

    # Dominant tone one-hot
    for tone in VALID_TONES:
        feature_names.append(f"tone_{tone}")
        cols.append((df["dominant_tone"] == tone).astype(float).to_numpy().reshape(n, 1))

    # Top topics one-hot (indicator: topic ∈ item.topics)
    for topic in top_topics:
        feature_names.append(f"topic_{topic}")
        cols.append(
            df["topics"]
            .apply(lambda lst, t=topic: 1.0 if t in lst else 0.0)
            .to_numpy()
            .reshape(n, 1)
        )

    X = np.hstack(cols) if cols else np.zeros((n, 0))
    y = (df["action"] == "up").astype(int).to_numpy()
    return X, y, feature_names


def _coefs_to_weights(coefs: dict[str, float]) -> Weights:
    """Translate per-feature coefficients into the Weights schema."""
    base = default_weights().model_dump()
    tone: dict[str, float] = {}
    topic_boost: dict[str, float] = {}
    target_length = "any"
    length_pref = 0.0

    # Find the strongest length bucket; that becomes target_length.
    best_bucket: tuple[str, float] | None = None
    for name, c in coefs.items():
        if name in ("depth", "novelty", "quality"):
            base[name] = float(c)
        elif name.startswith("length_"):
            bucket = name.split("_", 1)[1]
            if best_bucket is None or c > best_bucket[1]:
                best_bucket = (bucket, c)
        elif name.startswith("tone_"):
            tone[name[len("tone_") :]] = float(c)
        elif name.startswith("topic_"):
            topic_boost[name[len("topic_") :]] = float(c)

    if best_bucket is not None and best_bucket[1] > 0:
        target_length = best_bucket[0]
        length_pref = float(best_bucket[1])

    base["tone"] = tone
    base["topic_boost"] = topic_boost
    base["target_length"] = target_length
    base["length_pref"] = length_pref
    # Recency and feed_trust aren't fit from features here; keep defaults.
    return Weights.model_validate(base)


def fit_priors(db: Session) -> FittedPriors:
    """Fit a logistic regression on (up vs down) ~ features.

    Returns default weights with n_observations < MIN_OBSERVATIONS so we
    don't overfit to a handful of clicks.
    """
    df = _load_dataframe(db)
    n_obs = len(df)
    fitted_at = datetime.now(UTC)

    if n_obs < MIN_OBSERVATIONS or df["action"].nunique() < 2:
        log.info("priors: %d obs (< %d, or only one class) — returning defaults", n_obs, MIN_OBSERVATIONS)
        return FittedPriors(weights=default_weights(), n_observations=n_obs, fitted_at=fitted_at)

    top_topics = _top_topics(df, TOP_N_TOPICS)
    X, y, names = _build_features(df, top_topics)

    model = LogisticRegression(
        C=1.0,
        solver="liblinear",
        max_iter=200,
        class_weight="balanced",
    )
    model.fit(X, y)
    coefs = dict(zip(names, model.coef_.ravel().tolist()))
    weights = _coefs_to_weights(coefs)
    log.info("priors: fit on %d observations; weights=%s", n_obs, weights.model_dump())
    return FittedPriors(weights=weights, n_observations=n_obs, fitted_at=fitted_at)


def write_priors(db: Session, fitted: FittedPriors) -> PriorWeights:
    """Persist the latest fit to prior_weights (single-row, latest-wins)."""
    row = PriorWeights(
        weights=fitted.weights.model_dump(),
        fitted_at=fitted.fitted_at,
        n_observations=fitted.n_observations,
    )
    db.add(row)
    db.flush()
    return row


def latest_priors(db: Session) -> PriorWeights | None:
    return db.execute(
        select(PriorWeights).order_by(PriorWeights.fitted_at.desc()).limit(1)
    ).scalar_one_or_none()
