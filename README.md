# feed

A personal RSS reader that runs entirely on your laptop. RSS feeds are
polled overnight, a local LLM tags every article with topic/tone/depth
features, and a small linear ranker produces a 50-item daily queue
based on either a natural-language session query or learned priors
fitted from your own +1/−1 history.

The design goal is to *replace doomscrolly social feeds with a
curated queue you control*: no real-time updates during the workday,
no cloud LLM calls on the hot path, and every action persisted as
feedback for tomorrow's ranking.

See [`docs/spec.md`](./docs/spec.md) for the full design and
[`docs/plan.md`](./docs/plan.md) for the forward-looking work list.

## Features

- **Local-first.** SQLite for the hot path; the React app stays usable
  with no network at all. Supabase is a durable mirror for actions only.
- **Nightly ingestion.** `feed-worker` polls `feeds.yaml`, extracts
  article text with `trafilatura` (falls back to the RSS body when it's
  ≥300 words), and asks the LLM to label each item with:
  summary · topics · content type · depth · novelty · quality ·
  tone-scores (technical / philosophical / journalistic / casual /
  sensational) · estimated reading minutes.
- **Linear ranker** with all weights surfaced as JSON. Score formula:
  `feed_trust + depth + novelty + quality + recency + tone + topic +
  length + epsilon·rand`. Every weight is inspectable and hand-editable
  from the UI.
- **Natural-language session queries.** Type *"long-form philosophical
  essays"* and the LLM picks weights for you. The reasoning and the
  computed JSON show up in a Why panel that you can edit and re-apply.
- **Learned priors.** Once you've made ~8+ up/down ratings, a logistic
  regression over `(features → up/down)` runs nightly and the default
  session blends `0.7 · priors + 0.3 · exploration`.
- **Skip ≠ down.** Skips suppress an item from the queue for 7 days but
  aren't used as a negative training label.
- **Reader view.** In-app cleaned typography; original link and a
  Discuss dropdown (Hacker News / Reddit / X / Lobsters) on every card.
- **Hotkeys.** `f` upvote · `d` downvote · `s` skip · `j` next · `k` prev.
- **Single-password auth.** HTTP basic auth in front of the API; fine
  on top of Tailscale for personal use.

## Repo layout

```
api/        FastAPI app, ranking, LLM client, routes
worker/     Nightly batch: poll, extract, analyze, fit priors, sync
web/        Vite + React + TS + Tailwind SPA
alembic/    Schema migrations (SQLite)
supabase/   schema.sql to paste into the Supabase SQL editor
docs/       spec.md (current design), plan.md (remaining work),
            decisions.md (in-flight design notes)
feeds.yaml  Your feed list
```

## Prereqs

- macOS or Linux (the launchd setup in phase 6 is macOS-specific).
- Python 3.12+ via [`uv`](https://docs.astral.sh/uv/).
- Node 20+ and `pnpm`.
- [`ollama`](https://ollama.com) running locally with one model pulled.
  The default is `deepseek-r1`:
  ```
  ollama pull deepseek-r1
  ```
  Any other Ollama model works too — set `OLLAMA_MODEL` in `.env`.
- (Optional) A Supabase project for off-laptop action durability. Sync
  is silently skipped when `SUPABASE_URL` / `SUPABASE_KEY` are unset.

## Install

```bash
git clone git@github.com:wplohrmann/feed.git
cd feed

# Python env + deps
uv venv --python 3.12
uv pip install -e ".[dev]"

# JS deps
(cd web && pnpm install)

# Config
cp .env.example .env
# edit .env — at minimum set FEED_PASSWORD.

# Initialize the local SQLite DB
uv run alembic upgrade head
```

If you want Supabase sync, also paste `supabase/schema.sql` into the
SQL editor of your Supabase project. Then fill in `SUPABASE_URL` and
`SUPABASE_KEY` (the `anon` key is enough — RLS is off for these tables
in v1) in `.env`.

## First run

Edit `feeds.yaml` to taste, then bootstrap the worker so today's queue
has something in it:

```bash
uv run python -m worker.main --bootstrap
```

That polls every feed, fetches/extracts new articles, calls Ollama for
each new item, fits priors if you already had any actions, and writes
today's `daily_queue` row.

Useful flags:

- `--dry-run` — print what would happen; don't write to the DB.
- `--no-llm` — skip the Ollama step (handy to verify your `feeds.yaml`
  before paying analysis cost).
- `--no-sync` — skip the Supabase push for this run.
- `--feeds path/to/other.yaml` — point at a different feed list.

## Running the app (dev)

Two terminals:

```bash
# Terminal 1 — API on :8000
uv run uvicorn api.main:app --reload
```

```bash
# Terminal 2 — Vite dev server on :5173 (proxies /api to :8000)
cd web && pnpm dev
```

Open <http://localhost:5173>, enter the password from `.env`, and
you'll see today's queue.

## Using the app

**Query bar.** Type a phrase like *"deep technical writeups, nothing
from this week"* and hit Generate. The LLM picks ranker weights, a
fresh session row is recorded, and today's queue is regenerated. The
randomness slider next to it controls the per-session `epsilon` term
in the score function (`0` = pure ranker order; `1` = significantly
shuffled).

**Why panel.** Below the query bar after you generate a session. Shows
the LLM's stated reasoning and the actual weights JSON. Edit the JSON
and hit Apply to skip the LLM and use your override directly.

**Default mode.** With an empty query, the route blends the latest
fitted priors with exploration weights. The Why panel reads
*"Default mode — using learned priors from N actions"* (or the neutral
fallback if you haven't rated 8+ items yet).

**Card actions.**
- `+1` / `−1` / `skip` (buttons or `f` / `d` / `s` keys) — recorded as
  an `action` row keyed to the active session.
- **Reader** — in-app sanitized HTML of the extracted body.
- **Original** — opens the source URL.
- **Discuss** — dropdown of HN / Reddit / X / Lobsters search prefilled
  with the URL.

**Navigation.** `j` / `k` move the cursor between cards; the selected
card gets a violet ring. Hotkeys are ignored while typing into inputs.

## Tests

```bash
uv run pytest           # unit + integration; ollama/Supabase mocked
uv run pytest -m live   # opt-in suite that hits real network resources
```

The whole non-live suite runs in under two seconds. Integration tests
use an in-memory SQLite engine with a `StaticPool` so all connections
share one DB.

## Project status

Built out through phase 4 of [`docs/plan.md`](./docs/plan.md). Still to
do, roughly in order:

- **Phase 5** — Profiles page, query-history dropdown, done-for-today
  summary screen, prose feedback toggle, mobile polish.
- **Phase 6** — launchd `.plist` for the worker (3am) and API
  (KeepAlive on login), Tailscale serve config, README install steps
  for the deployed setup.

In-flight design decisions live in
[`docs/decisions.md`](./docs/decisions.md) until reviewed and folded
into the spec.
