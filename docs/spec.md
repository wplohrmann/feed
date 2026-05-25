# Spec: Personal RSS Feed System

## Goals

- Replace doomscrolly social feeds with a curated **daily queue** you control.
- Local-first: feeds, content, LLM, and API all run on your Mac. Reachable via Tailscale when remote.
- Per-session steering via natural-language queries that compile to **transparent feature weights** you can inspect and hand-edit.
- Every action (+1, -1, skip, prose) persists and feeds back into long-run ranking priors.
- No daytime RAM/CPU cost: all ingestion and LLM work happens overnight.

## Non-goals (v1)

- Multi-user.
- Embeddings / semantic retrieval (deferred — categorical + numeric + tone + summary is enough to start).
- Real-time updates during the workday — strictly nightly batch.
- First-class Twitter/X (no usable RSS without bridges; punt).

---

## Architecture

Three processes on the Mac:

1. **`feed-api`** — FastAPI on port 8000.
   - Serves the React SPA + JSON API.
   - HTTP basic auth middleware (single password from env var).
   - Read-mostly during the day. The only writes are actions, session queries, and profile edits. **No ollama calls during the day.**
2. **`feed-worker`** — Python entrypoint launched by **launchd** at ~3am local.
   - Polls RSS, fetches/extracts content, calls ollama, regenerates the daily queue, fits priors, syncs to Supabase.
   - Idle when not running. Zero RAM/CPU cost during work hours.
3. **`ollama`** — existing daemon. Only invoked by the nightly worker.

Storage:

- **Local SQLite** (`~/feed/feed.db`) — hot path. Items, features, queue, actions, profiles, query history.
- **Supabase Postgres** — durable mirror of actions (+ optionally feature rows). Satisfies the "stored persistently, not on my laptop" requirement. Worker syncs nightly; the daytime app never depends on Supabase being reachable.

Why both: keeps the daytime app fast and offline-tolerant, while actions (the irreplaceable signal) live in the cloud.

Reachability: laptop binds to `127.0.0.1:8000` plus the Tailscale interface. No public exposure. Basic auth as a second layer in case of a Tailscale ACL slip.

---

## Data Model

```text
items
  id              uuid PK
  url             text unique
  feed_id         text                -- references feeds.yaml entry
  title           text
  rss_summary     text                -- as provided by feed (may be null/empty)
  published_at    timestamptz
  fetched_at      timestamptz
  content_html    text                -- raw RSS body or extracted from URL
  content_text    text                -- plaintext used for LLM + previews
  word_count      int
  status          text                -- new | analyzed | failed

item_features                          -- one row per analyzed item
  item_id              uuid FK PK
  summary              text            -- 1-2 sentence preview (reused or LLM-generated)
  summary_source       text            -- 'rss' | 'llm'
  topics               text[]          -- normalized tags, e.g. ['ml','philosophy']
  content_type         text            -- paper|blog|news|tutorial|opinion|discussion|release
  reading_minutes      int
  depth                numeric         -- 0..1, shallow news -> deep analysis
  novelty              numeric         -- 0..1, rehash -> fresh idea
  quality              numeric         -- 0..1, low-effort -> substantive
  tone_scores          jsonb           -- {technical, philosophical, journalistic, casual, sensational} sums to 1
  dominant_tone        text
  model                text            -- which ollama model produced this
  generated_at         timestamptz

actions                                 -- unified +1 / -1 / skip table
  id           uuid PK
  item_id      uuid FK
  action       text                    -- 'up' | 'down' | 'skip'
  prose        text                    -- optional written feedback
  session_id   uuid                    -- ties action to query active at the time
  acted_at     timestamptz

sessions
  id           uuid PK
  query        text                    -- null = default mode
  weights      jsonb                   -- the actual weights used this session
  randomness   numeric                 -- epsilon, 0..1
  profile_id   uuid                    -- if started from a profile
  started_at   timestamptz

profiles
  id, name, query, weights (override), created_at, last_used_at

daily_queue
  date          date PK
  session_id    uuid
  item_ids      uuid[]                 -- ordered, 50 entries
  generated_at  timestamptz

prior_weights                          -- single row, refreshed nightly
  weights       jsonb
  fitted_at     timestamptz
  n_observations int
```

`query_history` is a `SELECT DISTINCT ON (query) ... FROM sessions WHERE query IS NOT NULL ORDER BY query, started_at DESC` — no separate table.

### Action semantics

- **`up`** (+1): positive signal. Feeds into prior fitting as a positive label.
- **`down`** (-1): negative signal. Feeds into prior fitting as a negative label.
- **`skip`**: neutral dismissal. *Not* used in prior fitting. Skipped items are suppressed from the daily queue for 7 days, then eligible again.
- *No action*: item stays in the library, fully eligible for future queues. (Persistent-library model.)

---

## Feed list — `feeds.yaml`

```yaml
feeds:
  - url: https://simonwillison.net/atom/everything/
    name: Simon Willison
    tags: [tech, ml]
    trust: 0.9        # per-feed prior, blended into ranker

  - url: https://www.reddit.com/r/MachineLearning/.rss
    name: r/MachineLearning
    tags: [ml, discussion]
    trust: 0.5
```

`trust` is a real ranker input. Feeds you systematically `-1` will see their effective trust decay through the long-run prior fit, even though the YAML value stays put.

---

## LLM feature extraction (nightly)

One ollama call per new item, structured JSON output. Default model: **`qwen2.5:7b`** (fits comfortably in 16GB unified RAM, ~1-2s/item, configurable).

Prompt sketch:

```
You are a content analyst. Given the article title, RSS-provided summary (may be empty),
and body text, output JSON:

  summary:         1-2 sentence preview. If the provided RSS summary is substantive
                   (>= 40 words, not just the first line of the body), copy it verbatim
                   and set summary_source = "rss". Otherwise write your own 1-2 sentences
                   and set summary_source = "llm".
  summary_source:  "rss" | "llm"
  topics:          1-5 lowercase tags (e.g. "ml", "philosophy", "rust")
  content_type:    paper|blog|news|tutorial|opinion|discussion|release
  reading_minutes: int
  depth:           0..1  (shallow news -> deep analysis)
  novelty:         0..1  (rehash -> fresh idea)
  quality:         0..1  (low-effort -> substantive)
  tone_scores:     {technical, philosophical, journalistic, casual, sensational}  (sum to 1)
```

Robustness:

- Constrained JSON output where ollama supports it; parse + retry twice on failure, then `status='failed'`.
- Sanity clamps (`reading_minutes >= word_count/250`).
- Topic tags normalized through a synonym map (`machine-learning` -> `ml`) so the tag space doesn't fragment.
- If RSS summary is present but the LLM judges it weak, the LLM rewrites and marks `summary_source = "llm"`. This keeps the user-facing preview consistent in quality.

---

## Ranker — weighted linear scoring

Score for item `i` given session weights `w`:

```
score(i) =  w.feed_trust    * feed.trust[i]
         +  w.depth         * features.depth[i]
         +  w.novelty       * features.novelty[i]
         +  w.quality       * features.quality[i]
         +  w.recency       * exp(-age_hours / w.half_life)
         +  Σ_t  w.tone[t]  * tone_scores[i][t]
         +  Σ_τ  w.topic[τ] * 1[τ ∈ topics[i]]
         +  w.length_pref   * length_match(reading_minutes, w.target_length)
         +  epsilon         * uniform(0, 1)
```

`epsilon` is the per-session **randomness slider** (0..1), surfaced in the UI next to the query box.

`half_life` is itself a weight the query LLM can set ("only fresh stuff" → low half-life).

### Query → weights

One ollama call at session start. Prompt:

```
The user wants to read content matching: "{query}"

Output JSON with weights for the ranker (omit any to use defaults):
  feed_trust, depth, novelty, quality, recency, half_life,
  tone:        {technical, philosophical, journalistic, casual, sensational}  each in [-1, 1]
  topic_boost: {topic_name: weight}                                            each in [-1, 1]
  target_length: short|medium|long|any
  length_pref:   0..1

Also include `reasoning`: 1-2 sentences explaining the choices.
```

The `reasoning` field is shown in a **"Why these results?"** panel in the UI, directly above an editable JSON view of the weights — so when the LLM gets it wrong you can override before generating the queue. This is the transparency knob.

### Default mode (no query)

```
weights = 0.7 * prior_weights + 0.3 * exploration_weights
```

- `prior_weights`: nightly logistic regression of `action ∈ {up, down} ~ features + feed_indicator`. Becomes more personalized over time.
- `exploration_weights`: roughly-uniform; pumps `epsilon` higher.
- Blend ratio is a setting. If you pick a saved profile, its weights take precedence over both.

Query history (recent typed queries) sits next to the saved-profile dropdown — one click to re-run.

### Feedback loop

Nightly, after ingestion:

```
fit logistic_regression(features → up/down) over all actions where action ∈ {up, down}
→ prior_weights
```

Skip actions are excluded from the fit (neutral signal). This is the seam where you can later swap in a fancier reranker (GBDT, embeddings + cosine) without disturbing the rest of the system — the contract is just "produce a weights dict from history".

---

## UI/UX (React + TS + Tailwind)

Single SPA, mobile-friendly responsive layout.

**Top of page**

- Query box ("Show me …")
- Saved-profiles dropdown + recent-queries dropdown
- Randomness slider (epsilon)
- "Why these results?" expandable: LLM reasoning + editable weights JSON

**Card list** (today's 50, ranked)

Each card shows:

- Title, source, estimated reading minutes
- 1-2 sentence summary (from `item_features.summary`)
- Topic tag chips + dominant-tone chip
- `+1` / `-1` / `skip` buttons; hotkeys `f` upvote, `d` downvote, `s` skip, `j` next, `k` prev
- **Open reader** → in-app cleaned view (typography focus)
- **Original** → external link
- **Discuss** dropdown — HN (Algolia), Reddit search, X search, Lobsters — each prefilled with the URL or title
- Optional prose feedback (expandable textarea attached to the action)

**Done-for-today**

After the 50th interaction: stats screen (counts of +1/-1/skip, topic mix, time read). Friction-gated "Give me 10 more" button with a "why?" prompt (recorded for later self-reflection, not blocking).

**Profiles page**

Name + save the current `(query, weights, randomness)` combo. Edit/delete. Marked `last_used_at` updates on use.

---

## Nightly batch (`feed-worker`, launchd @ 3am local)

Run order:

1. **Sync** pending actions → Supabase (idempotent upsert keyed on `id`).
2. **Poll** every feed in `feeds.yaml` via `feedparser`.
3. **Fetch & extract** content for each new item: prefer RSS-provided HTML if substantial (≥300 words), else `trafilatura` against the URL.
4. **Analyze**: one ollama call per `status='new'` item → `item_features`, set `status='analyzed'`.
5. **Re-fit priors** on the full `up`/`down` history → `prior_weights`.
6. **Generate today's `daily_queue`**: rank items < 14 days old in default mode, take top 50.

Rough budget: ~100 new items/night × ~3s end-to-end = ~5 min. Plenty of slack.

First-run case: worker has a `--bootstrap` flag you invoke manually after install — polls everything and seeds an initial queue without waiting for 3am.

Dry-run: `--dry-run` prints what it would do without writing to the DB. Useful for sanity-checking after editing `feeds.yaml`.

---

## Tech stack

- **Frontend**: Vite + React + TS + Tailwind. TanStack Query for data fetching. shadcn/ui components.
- **Backend**: FastAPI + SQLAlchemy + Alembic. uvicorn behind launchd.
- **DB**: SQLite (local) + Supabase Postgres (remote mirror).
- **Worker**: same Python codebase, separate entrypoint, launchd `.plist`.
- **Parsing/extraction**: `feedparser`, `trafilatura`.
- **LLM**: ollama HTTP API; default `qwen2.5:7b`.
- **Auth**: FastAPI HTTP basic on top of Tailscale; password from `.env`.

## Repo layout

```
feed/
  feeds.yaml
  docs/
    spec.md
    plan.md
  api/
    main.py            # FastAPI entrypoint
    models.py
    routes/{items,sessions,profiles,actions}.py
    auth.py
    ranking.py         # the linear scoring function
    llm.py             # query -> weights, prompts
  worker/
    poll.py extract.py analyze.py queue.py sync.py priors.py
    main.py            # nightly entrypoint (--bootstrap, --dry-run)
  web/                 # Vite + React app
  alembic/
  launchd/com.feed.worker.plist
  pyproject.toml
  .env.example
```

---

## Deferred / open

- **Embeddings + semantic rerank**: slot in alongside `ranking.py` once linear scoring shows its limits.
- **Bridges** (Twitter / YouTube / etc.): add an adapter layer parallel to `feedparser`.
- **PWA polish** for iOS-on-Tailscale (offline read, add-to-home-screen).
- **Auto-decay of feed `trust`** based on rolling action averages — easy to add once you have enough actions.
- **Notebook** for retrospective analysis: ship a Jupyter starter that loads from Supabase into pandas.
