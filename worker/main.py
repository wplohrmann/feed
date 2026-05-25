"""Worker CLI entrypoint. Run order: poll -> extract -> analyze -> queue.

Flags:
  --bootstrap   process everything available now (used on first install).
  --dry-run     print what would happen; no DB writes.
  --no-llm      skip the LLM step (items stay status='new'; useful when
                ollama isn't running and you just want to sanity-check
                feeds + extraction).
"""
from __future__ import annotations

import argparse
import logging
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session
from tqdm.auto import tqdm

from api.config import get_settings
from api.db import SessionLocal
from api.models import Item, ItemFeatures, UserWeights
from api.queue_builder import build_queue, write_daily_queue
from api.ranking import Weights, default_weights
from worker.analyze import ItemPayload, analyze
from worker.extract import get_content
from worker.feeds import default_feeds_path, load_feeds
from worker.ollama import OllamaClient
from worker.poll import poll
from worker.priors import fit_priors, predict_p_up, write_priors
from worker.sync import push_actions, push_features

log = logging.getLogger("worker")


class _TqdmLogHandler(logging.Handler):
    """Route log records through tqdm.write so they don't shred active bars."""
    def emit(self, record: logging.LogRecord) -> None:
        try:
            tqdm.write(self.format(record))
        except Exception:  # noqa: BLE001
            self.handleError(record)


def _setup_logging(verbose: bool) -> None:
    handler = _TqdmLogHandler()
    handler.setFormatter(
        logging.Formatter(
            fmt="%(asctime)s %(levelname)s %(name)s: %(message)s",
            datefmt="%H:%M:%S",
        )
    )
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(logging.DEBUG if verbose else logging.INFO)


def _existing_urls(db: Session) -> set[str]:
    return {row[0] for row in db.execute(select(Item.url)).all()}


def _poll_all(feeds_path: Path) -> list:
    feeds = load_feeds(feeds_path)
    all_items: list = []
    with tqdm(feeds, desc="poll", unit="feed", leave=False) as bar:
        for feed in bar:
            bar.set_postfix_str(feed.name, refresh=False)
            try:
                got = poll(feed)
                all_items.extend(got)
            except Exception as e:  # noqa: BLE001
                log.error("poll failed for %s: %s", feed.id, e)
    return all_items


def _ingest_new_items(db: Session, parsed_items, *, dry_run: bool) -> list[str]:
    """Insert items rows for URLs we haven't seen. Returns new item ids."""
    existing = _existing_urls(db)
    new_only = [p for p in parsed_items if p.url not in existing]
    new_ids: list[str] = []

    with tqdm(new_only, desc="ingest", unit="item", leave=False) as bar:
        for p in bar:
            existing.add(p.url)
            extracted = get_content(p.rss_content_html or p.rss_summary, p.url)
            bar.set_postfix_str(f"{extracted.word_count}w {extracted.source}", refresh=False)
            if dry_run:
                log.debug("[dry-run] would insert %s (%d words via %s)", p.url, extracted.word_count, extracted.source)
                continue
            item = Item(
                url=p.url,
                feed_id=p.feed_id,
                title=p.title,
                rss_summary=p.rss_summary,
                published_at=p.published_at,
                fetched_at=datetime.now(UTC),
                content_html=extracted.html,
                content_text=extracted.text,
                word_count=extracted.word_count,
                status="new",
            )
            db.add(item)
            db.flush()
            new_ids.append(item.id)
            log.debug("ingested %s (%d words)", p.url, extracted.word_count)
    return new_ids


def _analyze_pending(db: Session, client: OllamaClient | None, *, dry_run: bool) -> int:
    items: list[Item] = list(
        db.execute(select(Item).where(Item.status == "new")).scalars().all()
    )
    if not items:
        return 0
    if client is None:
        log.warning("LLM disabled — leaving %d items at status='new'", len(items))
        return 0

    n_analyzed = 0
    n_failed = 0
    t0 = time.monotonic()
    with tqdm(items, desc="analyze", unit="item", leave=True) as bar:
        for item in bar:
            payload = ItemPayload(
                title=item.title,
                rss_summary=item.rss_summary,
                content_text=item.content_text or "",
                word_count=item.word_count,
            )
            if dry_run:
                log.debug("[dry-run] would analyze %s", item.url)
                continue
            try:
                features = analyze(payload, client)
            except Exception as e:  # noqa: BLE001
                n_failed += 1
                log.warning("analyze failed for %s: %s", item.url, e)
                item.status = "failed"
                db.flush()
                bar.set_postfix(ok=n_analyzed, fail=n_failed, refresh=False)
                continue
            db.merge(
                ItemFeatures(
                    item_id=item.id,
                    summary=features.summary,
                    summary_source=features.summary_source,
                    topics=features.topics,
                    content_type=features.content_type,
                    reading_minutes=features.reading_minutes,
                    depth=features.depth,
                    novelty=features.novelty,
                    quality=features.quality,
                    tone_scores=features.tone_scores,
                    dominant_tone=features.dominant_tone,
                    model=features.model,
                )
            )
            item.status = "analyzed"
            db.flush()
            n_analyzed += 1
            bar.set_postfix(ok=n_analyzed, fail=n_failed, refresh=False)
    elapsed = time.monotonic() - t0
    log.info("Analyzed %d, failed %d in %.1fs (%.1fs/item)", n_analyzed, n_failed, elapsed, elapsed / max(1, len(items)))
    return n_analyzed


def _user_weights(db: Session) -> Weights:
    """Read the single saved weights row. Falls back to neutral defaults if
    the user has never submitted weights."""
    row = db.get(UserWeights, 1)
    if row is None:
        return default_weights()
    try:
        return Weights.model_validate(row.weights or {})
    except Exception:  # noqa: BLE001
        log.warning("user_weights row was invalid; falling back to defaults")
        return default_weights()


def _score_p_up(db: Session) -> int:
    """Recompute p_up for every analyzed item under the latest model. Skips
    when no model has been fit yet (p_up stays NULL)."""
    from worker.priors import latest_priors  # noqa: PLC0415

    model = latest_priors(db)
    if model is None or not (model.feature_names or []):
        log.info("p_up: no fitted model yet; leaving item_features.p_up NULL")
        return 0
    rows = list(db.execute(select(ItemFeatures)).scalars().all())
    n = 0
    with tqdm(rows, desc="p_up", unit="item", leave=False) as bar:
        for ft in bar:
            p = predict_p_up(ft, model)
            if p is None:
                continue
            ft.p_up = p
            n += 1
    db.flush()
    return n


def run(args: argparse.Namespace) -> int:
    _setup_logging(args.verbose)
    settings = get_settings()

    feeds_path = Path(args.feeds) if args.feeds else default_feeds_path()
    log.info("Using feeds at %s", feeds_path)
    log.info("DB: %s", settings.sqlite_url)

    db: Session = SessionLocal()
    try:
        # 1. Sync actions to Supabase (no-op if creds not set).
        if not args.dry_run and not args.no_sync:
            result = push_actions(db)
            if result.skipped:
                log.info("Skipping Supabase sync — %s", result.reason)
            else:
                log.info("Synced %d actions to Supabase", result.pushed)
            # Optional features push; safe to skip on failure.
            try:
                push_features(db)
            except Exception as e:  # noqa: BLE001
                log.warning("push_features failed (non-fatal): %s", e)
            db.commit()

        # 2. Poll feeds.
        parsed = _poll_all(feeds_path)
        log.info("Polled %d total entries across feeds", len(parsed))

        # 3. Ingest new items.
        new_ids = _ingest_new_items(db, parsed, dry_run=args.dry_run)
        log.info("Ingested %d new items", len(new_ids))

        # 4. Analyze.
        client = None
        if not args.no_llm:
            client = OllamaClient(host=settings.ollama_host, model=settings.ollama_model)
        n = _analyze_pending(db, client, dry_run=args.dry_run)
        log.debug("Analyzed %d items (summary printed above)", n)

        if args.dry_run:
            db.rollback()
            log.info("[dry-run] skipping priors fit and daily_queue write")
            return 0

        db.commit()

        # 5. Fit the p_up model.
        fitted = fit_priors(db)
        write_priors(db, fitted)
        log.info("Fit p_up model on %d observations", fitted.n_observations)
        db.commit()

        # 6. Score p_up for every analyzed item under the fresh model.
        n_scored = _score_p_up(db)
        log.info("Scored p_up for %d items", n_scored)
        db.commit()

        # 7. Read user-saved weights (or neutral defaults).
        weights = _user_weights(db)

        # 8. Generate today's queue.
        item_ids = build_queue(db, weights)
        queue = write_daily_queue(db, item_ids)
        db.commit()
        log.info("Generated daily_queue %s with %d items", queue.date, len(queue.item_ids))
    finally:
        db.close()
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="feed nightly worker")
    parser.add_argument("--bootstrap", action="store_true", help="first-run mode (currently identical to a normal run)")
    parser.add_argument("--dry-run", action="store_true", help="print actions; don't write")
    parser.add_argument("--no-llm", action="store_true", help="skip ollama analysis step")
    parser.add_argument("--no-sync", action="store_true", help="skip Supabase sync (sync is also skipped if no creds)")
    parser.add_argument("--feeds", help="path to feeds.yaml (default: repo root)")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args(argv)
    try:
        return run(args)
    except KeyboardInterrupt:
        log.warning("interrupted")
        return 130


if __name__ == "__main__":
    sys.exit(main())
