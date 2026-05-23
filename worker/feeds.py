"""Loader for `feeds.yaml`."""
from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import BaseModel, Field, HttpUrl


class Feed(BaseModel):
    url: HttpUrl
    name: str
    tags: list[str] = Field(default_factory=list)
    trust: float = Field(default=0.5, ge=0.0, le=1.0)

    @property
    def id(self) -> str:
        """Stable identifier used in items.feed_id."""
        return str(self.url)


class FeedsConfig(BaseModel):
    feeds: list[Feed]


def load_feeds(path: str | Path) -> list[Feed]:
    p = Path(path)
    with p.open() as f:
        raw = yaml.safe_load(f)
    return FeedsConfig.model_validate(raw).feeds


def default_feeds_path() -> Path:
    """Return path to repo-root feeds.yaml."""
    return Path(__file__).resolve().parent.parent / "feeds.yaml"
