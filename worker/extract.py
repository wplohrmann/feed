"""Content extraction. Prefer RSS-provided HTML if substantial, else
fetch the URL and extract with trafilatura."""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass

import trafilatura

log = logging.getLogger(__name__)

_HTML_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")
MIN_RSS_WORDS = 300


def _html_to_text(html: str | None) -> str:
    if not html:
        return ""
    # Quick + dirty for word counts on RSS-provided HTML. trafilatura handles
    # the real extraction job for URL-fetched pages.
    return _WS_RE.sub(" ", _HTML_TAG_RE.sub(" ", html)).strip()


def _word_count(text: str) -> int:
    return len([w for w in text.split() if w])


@dataclass
class Extracted:
    html: str
    text: str
    word_count: int
    source: str  # 'rss' | 'fetch' | 'empty'


def should_use_rss(rss_html: str | None) -> bool:
    return _word_count(_html_to_text(rss_html)) >= MIN_RSS_WORDS


def extract_from_url(url: str) -> Extracted:
    """Download `url` and extract the readable body via trafilatura."""
    downloaded = trafilatura.fetch_url(url)
    if downloaded is None:
        log.warning("trafilatura: failed to fetch %s", url)
        return Extracted(html="", text="", word_count=0, source="empty")
    text = trafilatura.extract(downloaded, include_comments=False, include_tables=False) or ""
    return Extracted(
        html=downloaded,
        text=text,
        word_count=_word_count(text),
        source="fetch",
    )


def get_content(rss_html: str | None, url: str) -> Extracted:
    """Decide between RSS-provided content and fetching the URL.

    Falls back from "use RSS" -> "fetch URL" -> "empty" gracefully.
    """
    if should_use_rss(rss_html):
        text = _html_to_text(rss_html)
        return Extracted(
            html=rss_html or "",
            text=text,
            word_count=_word_count(text),
            source="rss",
        )
    return extract_from_url(url)
