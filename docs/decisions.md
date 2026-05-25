# Decisions

Staging area for design decisions made during implementation that aren't unambiguously dictated by `spec.md` or `plan.md`. Each entry is reviewed; once approved, it is deleted from this file and folded into `spec.md` / `plan.md` if it changed how the system works.

Format per entry:

```
## <Short title>

**Context.** What prompted the decision.
**Choice.** What was decided.
**Alternatives considered.** What else was on the table, and why it wasn't picked.
```

---

## Default LLM: deepseek-r1 instead of qwen2.5:7b

**Context.** Spec defaulted to `qwen2.5:7b`. User confirmed they already have `deepseek-r1` pulled locally and want to start with that.

**Choice.** Default `OLLAMA_MODEL` is `deepseek-r1` in `.env.example` and `api/config.py`. The analyzer strips `<think>...</think>` blocks from responses before JSON parsing (deepseek-r1 is a reasoning model that emits its chain-of-thought inline). The model name is configurable, so swapping back to a non-reasoning model just requires editing `.env`.

**Alternatives considered.** Stick with the spec's `qwen2.5:7b` default. Rejected — the user has r1 ready and the analyzer only needs a small adaptation to handle the reasoning preamble; making them download a second model would be friction with no benefit at this stage.

## Python toolchain: uv with Python 3.12

**Context.** No `pyproject.toml` or `.python-version` in repo. System Python is 3.9; `uv` is installed with 3.14 already downloaded.

**Choice.** `uv` for env + dep management. Python 3.12.13 pinned (`requires-python = ">=3.12"` in pyproject) to avoid wheel-availability hassles on 3.14 with sklearn/scipy/supabase. `uv run` is the canonical entrypoint for backend commands; venv lives at `.venv/`.

**Alternatives considered.** Plain `python -m venv` + `pip` — works fine but slower and less reproducible than `uv`. Python 3.14 directly — bleeding edge, risk of a wheel build for sklearn/numpy/etc.

## SQLite type mappings

**Context.** Spec uses Postgres types (uuid, text[], jsonb, timestamptz) but our hot path is SQLite.

**Choice.** UUIDs → `String` (str repr). Arrays + jsonb → SQLAlchemy `JSON` (TEXT under the hood). `timestamptz` → `UTCDateTime` TypeDecorator: Python side is always timezone-aware UTC; SQLite storage is naive UTC strings (SQLite can't preserve tzinfo natively), with UTC reattached on read. `daily_queue.date` → `String` ISO-date primary key (SQLite has no proper DATE column). When/if a Supabase mirror is added with full features, the Postgres side can use native types — we'll map at the sync layer.

**Alternatives considered.** Postgres-only via Supabase from day one — rejected by spec (daytime app must be offline-tolerant). Custom TypeDecorator wrappers for UUID — overkill given SQLite stores them as TEXT anyway. Plain `DateTime(timezone=True)` for timestamps — rejected because SQLAlchemy's SQLite dialect silently drops tzinfo on roundtrip, so the flag is misleading.

## Schedule for `actions.action` enum and `items.status`

**Context.** Spec describes these as enums but doesn't pick a representation.

**Choice.** Plain `String` columns with values constrained in application code (`Action.action ∈ {'up','down','skip'}`, `Item.status ∈ {'new','analyzed','failed'}`). No DB-level CHECK constraints — easier to evolve.

**Alternatives considered.** SQLAlchemy `Enum` type with strict CHECK — pulled it because evolving values mid-development (e.g. adding `'saved'`) under SQLite means a batch-migration dance. Worth revisiting once values stabilize.

## Supabase optional at phase 0

**Context.** Phase 4 requires Supabase but earlier phases shouldn't fail when credentials are absent.

**Choice.** `Settings.supabase_enabled` returns False when `SUPABASE_URL` or `SUPABASE_KEY` is empty. The worker sync step (phase 4) checks this flag and logs "Supabase sync skipped — no credentials" instead of erroring. Local-first behavior is unaffected.

**Alternatives considered.** Require credentials always — rejected, makes phases 0-3 hard to demo without a Supabase project.

## Supabase schema is hand-applied

**Context.** Phase 4 syncs to Supabase but spec/plan don't describe how the Supabase tables come to exist.

**Choice.** Ship `supabase/schema.sql` (idempotent `CREATE TABLE IF NOT EXISTS …`) for the user to paste into Supabase's SQL editor before the first worker run. Postgres-side `id` columns use `text` to match SQLite's UUID-as-string storage without casting at the sync boundary.

**Alternatives considered.** A migration tool that runs against Supabase from Python — overkill for two tables that need to be created once. We can layer that in later if the schema starts churning.

## Priors translation to Weights schema

**Context.** Spec says "Coefficients flow back into the same `weights` schema the ranker already expects" but the sklearn model has features like `length_short`, `tone_technical`, `topic_<x>` that don't map 1:1 to the schema.

**Choice.** `_coefs_to_weights` maps:
- `depth`, `novelty`, `quality` → corresponding scalar fields.
- `length_<bucket>` coefficients → the bucket with the largest positive coefficient becomes `target_length`; its coefficient becomes `length_pref`. Other buckets are dropped (the ranker can't represent "I'm 0.2 short-positive and 0.4 long-positive" without changing the spec).
- `tone_<t>` → `weights.tone[t]`.
- `topic_<x>` → `weights.topic_boost[x]`.
- `feed_id` one-hot and reading-minutes regression aren't yet wired (the schema has no per-feed coefficient slot and `feed_trust` is multiplied by the YAML `trust`).
`feed_trust` and `recency` keep their defaults — the priors don't reshape them yet.

**Alternatives considered.** Extend `Weights` with a `feed_boost: dict[str, float]` — defer until we observe priors that disagree systematically with the YAML `trust` field. Adding it now would be a premature abstraction.

## Default-mode blend constant

**Context.** Spec: `weights = 0.7 * prior_weights + 0.3 * exploration_weights`.

**Choice.** `PRIOR_BLEND = 0.7` constant in `api/routes/sessions.py`. The blend is performed by `api.ranking.blend_weights`, which interpolates scalars and unions the tone/topic dicts. `target_length` uses the prior's choice unless it's `"any"`, in which case it falls through to exploration's choice.

**Alternatives considered.** Make it a setting — punted; spec describes it as fixed for now.

## Minimum observations before fitting

**Context.** With only a handful of clicks logistic regression is meaningless.

**Choice.** `MIN_OBSERVATIONS = 8`. Below that, `fit_priors` returns the default weights (the same path is taken if all actions share one class). The default-mode response carries `reasoning="Default mode — no priors fitted yet, using neutral baseline."` so the UI can distinguish.

**Alternatives considered.** 20+ for stability — too long a warm-up given solo use; 8 lets the demo flip into "real priors" mode after a single morning's worth of ratings.
