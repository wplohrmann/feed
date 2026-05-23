"""Cache feeds.yaml so the API can resolve feed_id -> display name without
hitting disk per request."""
from __future__ import annotations

from pathlib import Path

from worker.feeds import default_feeds_path, load_feeds


class FeedRegistry:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or default_feeds_path()
        self._by_id: dict[str, str] = {}
        self._loaded = False

    def _load(self) -> None:
        if self._loaded:
            return
        try:
            feeds = load_feeds(self.path)
            self._by_id = {f.id: f.name for f in feeds}
        except FileNotFoundError:
            self._by_id = {}
        self._loaded = True

    def name_for(self, feed_id: str) -> str:
        self._load()
        return self._by_id.get(feed_id, feed_id)

    def trust_for(self, feed_id: str) -> float | None:
        """Phase 3 will use this; phase 2 just needs name lookup."""
        # We re-parse on the trust path because trust is rarely needed and
        # we don't want a separate cache layer to drift.
        self._load()
        # If we ever need this hot, we can extend the registry to store trust too.
        return None


registry = FeedRegistry()
