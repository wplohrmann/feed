"""Cache feeds.yaml so the API/ranker can resolve feed_id -> {name, trust}
without hitting disk per request."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from worker.feeds import default_feeds_path, load_feeds


@dataclass
class FeedInfo:
    name: str
    trust: float


class FeedRegistry:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or default_feeds_path()
        self._by_id: dict[str, FeedInfo] = {}
        self._loaded = False

    def _load(self) -> None:
        if self._loaded:
            return
        try:
            feeds = load_feeds(self.path)
            self._by_id = {f.id: FeedInfo(name=f.name, trust=f.trust) for f in feeds}
        except FileNotFoundError:
            self._by_id = {}
        self._loaded = True

    def reload(self) -> None:
        self._loaded = False
        self._load()

    def info(self, feed_id: str) -> FeedInfo:
        self._load()
        return self._by_id.get(feed_id, FeedInfo(name=feed_id, trust=0.5))

    def name_for(self, feed_id: str) -> str:
        return self.info(feed_id).name

    def trust_for(self, feed_id: str) -> float:
        return self.info(feed_id).trust


registry = FeedRegistry()
