# Implementation Plan

Companion to [`spec.md`](./spec.md). Phases are ordered so each ends in something *runnable end-to-end* — never a half-wired layer. Earlier phases use stubs where later ones will plug in real components.

## Phasing overview

| Phase | Outcome you can demo |
|-------|----------------------|
| 0 | Empty FastAPI + React app, basic auth works, DB migrations run cleanly |
| 1 | Worker can poll feeds, extract content, call ollama, populate `items` + `item_features` from the CLI |
| 2 | Open the React app, see today's queue (ranked trivially by recency), rate items with +1/-1/skip, see ratings persist |
| 3 | Type a session query, the ranker uses LLM-derived weights, results visibly change, "Why these results?" panel works |
| 4 | Default mode uses learned priors from your actions; actions sync to Supabase nightly |
| 5 | Profiles, query history, done-for-today, mobile-friendly polish |
| 6 | Worker + API run under launchd; Tailscale access verified from phone |

Each phase ends with a manual demo checkpoint listed at the bottom of its section.

---

## Phase 0 — Scaffold

**Goal**: empty app boots, auth works, migrations apply.

### Backend

1. `pyproject.toml` with: `fastapi`, `uvicorn[standard]`, `sqlalchemy`, `alembic`, `pydantic-settings`, `python-multipart`, `httpx`, `feedparser`, `trafilatura`, `pyyaml`, `scikit-learn`, `pandas`, `supabase-py`. Dev: `pytest`, `pytest-asyncio`, `respx`, `ruff`.
2. `.env.example` with `FEED_PASSWORD`, `OLLAMA_HOST`, `OLLAMA_MODEL`, `SUPABASE_URL`, `SUPABASE_KEY`, `FEED_DB_PATH`.
3. `api/main.py`: FastAPI app with HTTP basic auth middleware reading `FEED_PASSWORD`, single `/health` endpoint.
4. `api/models.py`: SQLAlchemy declarative models for every table in the spec.
5. `alembic/` initialized; first migration creates all tables.
6. `api/db.py`: session factory pointing at `FEED_DB_PATH` (default `~/feed/feed.db`).

### Frontend

7. `web/` — Vite + React + TS + Tailwind scaffold. shadcn/ui init. TanStack Query installed.
8. Dev-only proxy in `vite.config.ts` from `/api/*` to `http://127.0.0.1:8000`.
9. Hello-world page that hits `GET /api/health` with basic auth from a saved env-driven password (dev convenience; prod prompts the browser).

### Demo checkpoint

- `alembic upgrade head` succeeds.
- `uvicorn api.main:app` boots; `curl -u :test http://localhost:8000/health` → 200.
- `pnpm dev` in `web/` shows "ok" from the health endpoint.

---

## Phase 1 — Ingestion (worker only, no UI yet)

**Goal**: run `python -m worker.main --bootstrap` and end up with rows in `items` + `item_features`.

1. `feeds.yaml` at repo root with 3–5 starter feeds (mix of blogs, HN top, a subreddit RSS).
2. `worker/feeds.py`: YAML loader → list of `Feed(url, name, tags, trust)` objects. Validates with Pydantic.
3. `worker/poll.py`: `poll(feed) -> list[ParsedItem]` using `feedparser`. Returns the URL, title, RSS summary, published_at, and raw RSS content/HTML if present. Deduplicates against existing `items.url`.
4. `worker/extract.py`:
   - `should_use_rss(rss_content) -> bool`: true if ≥300 words of body content.
   - `extract_from_url(url) -> (html, text, word_count)` using `trafilatura`.
   - Single `get_content(item)` entrypoint deciding which path to take.
5. `worker/analyze.py`:
   - `OllamaClient` (thin httpx wrapper over `/api/chat`, configured for JSON-only output).
   - `analyze(item) -> ItemFeatures`: builds the prompt from spec, calls ollama, parses + validates JSON via Pydantic, applies sanity clamps and topic-synonym normalization.
   - Two retries on parse failure, then mark `status='failed'`.
6. `worker/topics.py`: synonym map (`machine-learning` → `ml`, etc.) + `normalize(tags)`.
7. `worker/queue.py`: **trivial** ranker for v0 — score = `recency_decay(published_at)`. Returns top 50.
8. `worker/main.py`: CLI entrypoint with `--bootstrap` (process all feeds now) and `--dry-run` (print, don't write). Runs the full pipeline: poll → extract → analyze → generate queue.

### Demo checkpoint

- `python -m worker.main --bootstrap` against ollama running locally produces:
  - N `items` rows
  - N `item_features` rows (or `status='failed'` rows for the ones the LLM choked on)
  - One `daily_queue` row for today with 50 `item_ids`
- Re-running is idempotent.

---

## Phase 2 — API + thin UI slice

**Goal**: open the React app, scroll today's queue, rate items, refresh page and see the ratings stuck.

### Backend routes

1. `api/routes/items.py`:
   - `GET /api/items/today` → returns today's `daily_queue` joined with `items` + `item_features`. Includes feed name + a tone/topic-aware card payload.
   - `GET /api/items/{id}` → full item with extracted content for the reader.
2. `api/routes/actions.py`:
   - `POST /api/actions` body `{item_id, action, prose?, session_id?}` → insert row into `actions`.
   - `GET /api/actions?item_id=...` → return existing actions for an item (so UI can show "you upvoted this last week").
3. `api/routes/sessions.py`:
   - `POST /api/sessions` body `{query?}` → for now, creates a session row with `query=null`, `weights={}` (we'll wire the real ranker in Phase 3). Returns `session_id`.

### Frontend

4. `web/src/api/` thin TanStack-Query hooks for the routes above.
5. `web/src/pages/Today.tsx`: fetches `/api/items/today`, renders cards in a single column.
6. `web/src/components/ItemCard.tsx`: title, source, reading minutes, summary, topic chips, dominant-tone chip, +1/-1/skip buttons, Open Reader, Original link, Discuss dropdown (HN/Reddit/X/Lobsters with prefilled URL or title).
7. `web/src/pages/Reader.tsx`: shows `content_html` cleaned via a small sanitizer, with the same action footer.
8. `web/src/hooks/useHotkeys.ts`: `f` up, `d` down, `s` skip, `j` next, `k` prev.

### Discussion links

Single small helper:
```ts
discussLinks(url, title) → {
  hn: `https://hn.algolia.com/?q=${encodeURIComponent(url)}`,
  reddit: `https://www.reddit.com/search?q=url%3A${encodeURIComponent(url)}`,
  x: `https://twitter.com/search?q=${encodeURIComponent(url)}`,
  lobsters: `https://lobste.rs/search?q=${encodeURIComponent(url)}&what=stories`,
}
```

### Demo checkpoint

- Open `http://localhost:5173`, see 50 cards.
- Click `f` on an item; refresh; the +1 is still there (queried from `/api/actions`).
- Click "Open Reader" → cleaned text rendered.
- Click Discuss → HN search opens in a new tab with the URL prefilled.

---

## Phase 3 — Ranking and session queries

**Goal**: type a query, the displayed queue changes accordingly, and you can see *why*.

1. `api/ranking.py`:
   - `score(features, feed_trust, weights, epsilon)` → float, exactly the formula in the spec.
   - `default_weights()` — neutral baseline.
   - `length_match(minutes, target)` helper.
2. `api/llm.py`:
   - `query_to_weights(query: str) -> WeightsResponse`: one ollama call, JSON-validated against a Pydantic model that has every weight in the spec plus `reasoning`.
   - Falls back to `default_weights()` if the call fails or times out; returns a `degraded=True` flag so the UI can surface the failure.
3. `api/routes/sessions.py` upgraded:
   - `POST /api/sessions` body `{query?, randomness?, profile_id?}` →
     - If `query`: call `query_to_weights`.
     - Else if `profile_id`: load profile's saved weights.
     - Else: default-mode (Phase 4 blends in priors; for now use neutral).
     - Persist `session`, generate a queue inline (rank all items < 14d old, take 50), persist `daily_queue` (overwriting today's row).
     - Return `{session_id, weights, reasoning, randomness, item_ids}`.
4. Move ranking out of the worker's nightly job into a shared `ranking.py` used by both worker (for the default nightly queue) and API (for on-demand session queues).
5. `web/src/components/QueryBar.tsx`:
   - Text input ("Show me …").
   - Randomness slider (epsilon).
   - Submit → calls `POST /api/sessions`, replaces today's items in the cache.
6. `web/src/components/WhyPanel.tsx`:
   - Collapsed by default. Expands to show LLM `reasoning` + an editable JSON view of the weights.
   - Edit → `POST /api/sessions` with `{weights: <edited>}` (skip the LLM step), regenerate queue.

### Demo checkpoint

- Type "long-form philosophical essays" — queue visibly reorders. Reasoning panel shows tone/length picks.
- Crank epsilon to 1.0 — queue looks more random.
- Edit `tone.philosophical` from 0.4 → 1.0 in the JSON view, regenerate, see philosophical items rise.

---

## Phase 4 — Priors + Supabase sync

**Goal**: default-mode queue reflects your accumulated up/down history; ratings live in Supabase as well as locally.

1. `worker/priors.py`:
   - `fit_priors(actions_df, features_df) -> dict` using `sklearn.linear_model.LogisticRegression`.
   - Features: depth, novelty, quality, reading_minutes (bucketed), one-hot feed_id, one-hot dominant_tone, one-hot top-N topics.
   - Coefficients flow back into the same `weights` schema the ranker already expects.
   - Skip rows excluded; only `up`/`down` are fit.
   - Writes one row into `prior_weights`.
2. `worker/sync.py`:
   - `push_actions()`: upsert all `actions` to Supabase (`on_conflict=id`).
   - `push_features()` (optional): upsert features so retrospective analysis off-laptop is possible.
   - Resumable: track last `acted_at` synced in a `sync_state` row.
3. Update `worker/main.py` order: sync → poll → extract → analyze → fit_priors → generate default queue.
4. Update `api/routes/sessions.py` default-mode branch: blend `0.7 * prior_weights + 0.3 * exploration_weights` (where `exploration_weights` is neutral with `epsilon` bumped).
5. UI: when default-mode is in effect, the WhyPanel reads "Default mode — using learned priors from N actions" instead of LLM reasoning.

### Demo checkpoint

- After ~20 manual +1/-1s, run the worker. `prior_weights` row populates.
- Open app with no query. Items align with what you upvoted.
- Check Supabase dashboard — actions are there.

---

## Phase 5 — UX polish

**Goal**: feels like a real app you'd reach for in the morning.

1. **Profiles page** (`web/src/pages/Profiles.tsx`):
   - List + CRUD. Each profile = `(name, query, weights, randomness)`.
   - Apply-profile updates the session.
2. **Query history dropdown** in the QueryBar — last 20 distinct queries, ordered by recency.
3. **Done-for-today state**:
   - After the 50th action on items in today's queue, the page replaces cards with a stats panel: counts of +1 / -1 / skip, topic mix (bar chart), estimated time read.
   - "Give me 10 more" button → friction modal asking "why?" (free text, stored as a `more_requests` row — new tiny table).
4. **Prose feedback**:
   - On the action buttons, a small "✎" toggle reveals a textarea. Saving submits as `prose` on the action row.
5. **Mobile pass**:
   - Card list collapses to single-column at narrow widths.
   - Hotkey hints hidden on touch.
   - Reader page uses `max-w-prose` typography.
6. **Empty / error states**:
   - "No queue for today yet" with a button to trigger a manual `POST /api/sessions` (default mode) — useful between worker runs.
   - LLM failure on query → degraded banner offering "try again" or "use defaults".

### Demo checkpoint

- Save a "morning reading" profile, log out, log in, profile loads with one click.
- Skip 50 items in a row → "done for today" appears.
- Open the app on your phone over Tailscale, scroll, rate.

---

## Phase 6 — Deployment

1. **launchd `.plist` for the worker** (`launchd/com.feed.worker.plist`):
   - `StartCalendarInterval`: 3am daily.
   - Wraps `python -m worker.main` with a logged-in user context (so it can see ollama).
   - Logs to `~/feed/logs/worker.log` with rotation.
2. **launchd `.plist` for the API** (`launchd/com.feed.api.plist`):
   - `KeepAlive: true`, run on login.
   - Binds to `127.0.0.1:8000` and the Tailscale interface (`tailscale0`).
   - `RunAtLoad: true`.
3. **Tailscale**:
   - Verify the Mac is in your tailnet.
   - Add a serve config: `tailscale serve --bg --tls 8000 http://127.0.0.1:8000` (HTTPS via tailnet certs).
   - Confirm phone can reach `https://<machine>.<tailnet>.ts.net`.
4. **README install steps**:
   - Prereqs (ollama with `qwen2.5:7b` pulled, Supabase project created, Tailscale joined).
   - `pip install -e .`
   - `cp .env.example .env` and fill in.
   - `alembic upgrade head`
   - `python -m worker.main --bootstrap`
   - `launchctl bootstrap gui/$UID launchd/com.feed.{api,worker}.plist`
   - `tailscale serve --bg --tls 8000 http://127.0.0.1:8000`

### Demo checkpoint

- Reboot Mac → both processes back up on login.
- Worker fires at 3am (verify via log).
- Open the Tailscale URL on phone, log in with basic auth, rate items.

---

## Test strategy

### Unit (fast, run on every save)

- `api/ranking.py`: deterministic given fixed weights + features. Property-based tests with `hypothesis`: monotonicity (raising `w.depth` can only increase score for items with positive `depth`).
- `worker/topics.py`: synonym normalization is idempotent and case-insensitive.
- `worker/analyze.py::parse_llm_output`: feed it real outputs, malformed outputs, missing-field outputs.
- `api/llm.py::query_to_weights` with `respx` mocking ollama.

### Integration (slower, run before merging phases)

- Fixture RSS files under `tests/fixtures/rss/`: one full-content blog, one summary-only feed, one Atom, one with an entity-encoded title. Verify the pipeline produces sane `items` rows.
- Fixture HTML under `tests/fixtures/html/`: verify `trafilatura` extraction word counts match expected snapshots.
- API integration: spin up FastAPI in-process, hit routes with a test client.

### Live (gated)

- `@pytest.mark.live`: one test per layer that hits the real network (ollama, Supabase). Default-skipped; opt-in via `pytest -m live`.

### Manual

- `worker/main.py --dry-run` after every `feeds.yaml` change.
- A "shadow" mode for ranker changes: after Phase 4, optionally regenerate the queue with both old + new weights and diff the top-50 lists.

---

## Explicit non-tasks for v1

To prevent scope drift, the following are deferred and should be rejected if they come up mid-build:

- Embedding-based retrieval.
- Twitter/X/YouTube bridges.
- Native mobile app.
- Multi-user, sharing, social features.
- Read-state sync across multiple Macs.
- Auto-decay of `feeds.yaml` `trust` based on actions (priors absorb this implicitly; explicit decay can wait).
- A management UI for `feeds.yaml` — editing the file is fine.

---

## Rough effort estimate

Solo, evenings/weekend, assuming you've used FastAPI + React before:

| Phase | Estimate |
|-------|----------|
| 0 | 1 evening |
| 1 | 2 evenings |
| 2 | 2 evenings |
| 3 | 2 evenings |
| 4 | 1 evening |
| 5 | 2 evenings |
| 6 | 1 evening |
| **Total** | **~11 evenings** to fully-deployed v1 |

Phase 2 is the first "wow" checkpoint — you'd have a working personal reader by evening 5.
