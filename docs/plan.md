# Implementation Plan

Companion to [`spec.md`](./spec.md). Phases are ordered so each ends in something *runnable end-to-end* — never a half-wired layer. Earlier phases use stubs where later ones will plug in real components.

## Phasing overview

| Phase | Outcome you can demo |
|-------|----------------------|
| 5 | Done-for-today, prose feedback, mobile-friendly polish |
| 6 | Worker + API run under launchd; Tailscale access verified from phone |

Each phase ends with a manual demo checkpoint listed at the bottom of its section.

---

## Phase 5 — UX polish

**Goal**: feels like a real app you'd reach for in the morning.

1. **Done-for-today state**:
   - After the 50th action on items in today's queue, the page replaces cards with a stats panel: counts of +1 / -1 / skip, topic mix (bar chart), estimated time read.
   - "Give me 10 more" button → friction modal asking "why?" (free text, stored as a `more_requests` row — new tiny table).
2. **Prose feedback**:
   - On the action buttons, a small "✎" toggle reveals a textarea. Saving submits as `prose` on the action row.
3. **Mobile pass**:
   - Card list collapses to single-column at narrow widths.
   - Hotkey hints hidden on touch.
   - Reader page uses `max-w-prose` typography.
4. **Empty / error states**:
   - "No queue for today yet" with copy pointing at `python -m worker.main --bootstrap`.

### Demo checkpoint

- Adjust a couple of weights, submit, reload — values persist.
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
   - `make install`
   - `cp .env.example .env` and fill in.
   - `make migrate`
   - `make bootstrap`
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
- `worker/priors.py`: `predict_p_up` is deterministic given fixed coefficients; output in [0, 1].

### Integration (slower, run before merging phases)

- Fixture RSS files under `tests/fixtures/rss/`: one full-content blog, one summary-only feed, one Atom, one with an entity-encoded title. Verify the pipeline produces sane `items` rows.
- Fixture HTML under `tests/fixtures/html/`: verify `trafilatura` extraction word counts match expected snapshots.
- API integration: spin up FastAPI in-process, hit routes with a test client.

### Live (gated)

- `@pytest.mark.live`: one test per layer that hits the real network (ollama, Supabase). Default-skipped; opt-in via `pytest -m live`.

### Manual

- `worker/main.py --dry-run` after every `feeds.yaml` change.

---

## Explicit non-tasks for v1

To prevent scope drift, the following are deferred and should be rejected if they come up mid-build:

- Embedding-based retrieval.
- Twitter/X/YouTube bridges.
- Native mobile app.
- Multi-user, sharing, social features.
- Read-state sync across multiple Macs.
- Auto-decay of `feeds.yaml` `trust` based on actions (the `p_up` model already absorbs this implicitly; explicit decay can wait).
- A management UI for `feeds.yaml` — editing the file is fine.
- Saved weight presets / named profiles. The single saved weights row is enough.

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
