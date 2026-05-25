"""Fit the p_up logistic regression and persist its coefficients.

The ranker contract is: given a fitted PriorModel + an ItemFeatures row,
`predict_p_up` returns a probability in [0, 1]. The ranker then weights this
column like any other linear feature via `Weights.p_up`.
"""
from __future__ import annotations

import logging
import math
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.models import Action, ItemFeatures, PriorModel
from api.ranking import VALID_TONES

log = logging.getLogger(__name__)

# How many topic columns to one-hot encode. Keeps the model from
# overfitting on tail tags with ~1 example.
TOP_N_TOPICS = 15
MIN_OBSERVATIONS = 8  # below this, do not fit


@dataclass
class FittedModel:
    coefficients: dict[str, float]
    intercept: float
    feature_names: list[str]
    n_observations: int
    fitted_at: datetime

    @property
    def is_fit(self) -> bool:
        return bool(self.feature_names) and self.n_observations >= MIN_OBSERVATIONS


def _bucket_minutes(m: int) -> str:
    if m < 5:
        return "short"
    if m < 20:
        return "medium"
    return "long"


def _feature_vector(
    *,
    depth: float,
    novelty: float,
    quality: float,
    reading_minutes: int,
    dominant_tone: str,
    topics: list[str],
    feature_names: list[str],
) -> np.ndarray:
    """Build the feature vector for a single item in the order given by
    `feature_names`. Used for both training rows and prediction."""
    bucket = _bucket_minutes(int(reading_minutes))
    topic_set = set(topics or [])
    vec = np.zeros(len(feature_names), dtype=float)
    for i, name in enumerate(feature_names):
        if name == "depth":
            vec[i] = float(depth)
        elif name == "novelty":
            vec[i] = float(novelty)
        elif name == "quality":
            vec[i] = float(quality)
        elif name.startswith("length_"):
            vec[i] = 1.0 if name == f"length_{bucket}" else 0.0
        elif name.startswith("tone_"):
            vec[i] = 1.0 if dominant_tone == name[len("tone_"):] else 0.0
        elif name.startswith("topic_"):
            vec[i] = 1.0 if name[len("topic_"):] in topic_set else 0.0
    return vec


def _load_dataframe(db: Session) -> pd.DataFrame:
    rows = db.execute(
        select(
            Action.item_id,
            Action.action,
            ItemFeatures.depth,
            ItemFeatures.novelty,
            ItemFeatures.quality,
            ItemFeatures.reading_minutes,
            ItemFeatures.dominant_tone,
            ItemFeatures.topics,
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
                depth=float(r.depth or 0.0),
                novelty=float(r.novelty or 0.0),
                quality=float(r.quality or 0.0),
                reading_minutes=int(r.reading_minutes or 1),
                dominant_tone=r.dominant_tone or "journalistic",
                topics=list(r.topics or []),
            )
            for r in rows
        ]
    )


def _top_topics(df: pd.DataFrame, k: int) -> list[str]:
    counter: Counter[str] = Counter()
    for row in df["topics"]:
        for t in row:
            counter[t] += 1
    return [t for t, _ in counter.most_common(k)]


def _feature_names(top_topics: list[str]) -> list[str]:
    names = ["depth", "novelty", "quality"]
    names += [f"length_{b}" for b in ("short", "medium", "long")]
    names += [f"tone_{t}" for t in VALID_TONES]
    names += [f"topic_{t}" for t in top_topics]
    return names


def _empty(fitted_at: datetime, n_obs: int) -> FittedModel:
    return FittedModel(
        coefficients={},
        intercept=0.0,
        feature_names=[],
        n_observations=n_obs,
        fitted_at=fitted_at,
    )


def fit_priors(db: Session) -> FittedModel:
    """Fit a logistic regression on (up vs down) ~ features. Returns an
    empty (unfit) model when we don't have enough data to learn from."""
    df = _load_dataframe(db)
    n_obs = len(df)
    fitted_at = datetime.now(UTC)

    if n_obs < MIN_OBSERVATIONS or df["action"].nunique() < 2:
        log.info(
            "p_up: %d obs (< %d, or only one class) — skipping fit",
            n_obs, MIN_OBSERVATIONS,
        )
        return _empty(fitted_at, n_obs)

    top_topics = _top_topics(df, TOP_N_TOPICS)
    feature_names = _feature_names(top_topics)

    X = np.vstack([
        _feature_vector(
            depth=row.depth,
            novelty=row.novelty,
            quality=row.quality,
            reading_minutes=row.reading_minutes,
            dominant_tone=row.dominant_tone,
            topics=row.topics,
            feature_names=feature_names,
        )
        for row in df.itertuples()
    ])
    y = (df["action"] == "up").astype(int).to_numpy()

    model = LogisticRegression(
        C=1.0,
        solver="liblinear",
        max_iter=200,
        class_weight="balanced",
    )
    model.fit(X, y)
    coefs = dict(zip(feature_names, model.coef_.ravel().tolist()))
    log.info("p_up: fit on %d obs; intercept=%.3f", n_obs, float(model.intercept_[0]))
    return FittedModel(
        coefficients=coefs,
        intercept=float(model.intercept_[0]),
        feature_names=feature_names,
        n_observations=n_obs,
        fitted_at=fitted_at,
    )


def write_priors(db: Session, fitted: FittedModel) -> PriorModel:
    """Persist the latest fit as a new prior_model row (latest-wins on read)."""
    row = PriorModel(
        coefficients=fitted.coefficients,
        intercept=fitted.intercept,
        feature_names=fitted.feature_names,
        fitted_at=fitted.fitted_at,
        n_observations=fitted.n_observations,
    )
    db.add(row)
    db.flush()
    return row


def latest_priors(db: Session) -> PriorModel | None:
    return db.execute(
        select(PriorModel).order_by(PriorModel.fitted_at.desc()).limit(1)
    ).scalar_one_or_none()


def predict_p_up(features: ItemFeatures, model: PriorModel) -> float | None:
    """Return P(up | features) under the stored model, or None if the model
    is empty / not yet fit."""
    feature_names = list(model.feature_names or [])
    if not feature_names:
        return None
    coefs = model.coefficients or {}
    vec = _feature_vector(
        depth=float(features.depth or 0.0),
        novelty=float(features.novelty or 0.0),
        quality=float(features.quality or 0.0),
        reading_minutes=int(features.reading_minutes or 1),
        dominant_tone=features.dominant_tone or "journalistic",
        topics=list(features.topics or []),
        feature_names=feature_names,
    )
    coef_vec = np.array([float(coefs.get(name, 0.0)) for name in feature_names])
    logit = float(model.intercept or 0.0) + float(np.dot(coef_vec, vec))
    # Numerically stable sigmoid.
    if logit >= 0:
        ez = math.exp(-logit)
        return 1.0 / (1.0 + ez)
    ez = math.exp(logit)
    return ez / (1.0 + ez)
