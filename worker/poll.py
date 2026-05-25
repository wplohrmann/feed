"""Poll RSS feeds with feedparser. Yields ParsedItem records per entry."""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from datetime import UTC, datetime

import feedparser

from .feeds import Feed

log = logging.getLogger(__name__)


@dataclass
class ParsedItem:
    url: str
    feed_id: str
    title: str
    rss_summary: str | None
    rss_content_html: str | None
    published_at: datetime | None


def _struct_time_to_dt(st: time.struct_time | None) -> datetime | None:
    if st is None:
        return None
    return datetime.fromtimestamp(time.mktime(st), tz=UTC).replace(tzinfo=None)


def _first_content(entry) -> str | None:
    """Pull the richest HTML body the feed provides, if any."""
    if hasattr(entry, "content") and entry.content:
        # feedparser exposes content as a list of dicts with 'value'.
        for c in entry.content:
            if c.get("value"):
                return c["value"]
    if entry.get("summary_detail", {}).get("type", "").startswith("text/html"):
        return entry.get("summary")
    return None


def poll(feed: Feed) -> list[ParsedItem]:
    """Fetch and parse a feed. Returns a list of ParsedItem in feed order."""
    log.info("Polling %s", feed.id)
    parsed = feedparser.parse(str(feed.url))
    if parsed.bozo and not parsed.entries:
        log.warning("Bozo feed and no entries for %s: %s", feed.id, parsed.bozo_exception)
        return []

    out: list[ParsedItem] = []
    for entry in parsed.entries:
        url = entry.get("link")
        if not url:
            continue
        title = (entry.get("title") or "").strip()
        summary = entry.get("summary")
        content_html = _first_content(entry)
        published = _struct_time_to_dt(
            entry.get("published_parsed") or entry.get("updated_parsed")
        )
        out.append(
            ParsedItem(
                url=url,
                feed_id=feed.id,
                title=title,
                rss_summary=summary,
                rss_content_html=content_html,
                published_at=published,
            )
        )
    log.info("Got %d entries from %s", len(out), feed.id)
    return out
