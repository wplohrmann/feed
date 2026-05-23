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

**Choice.** UUIDs → `String` (str repr). Arrays + jsonb → SQLAlchemy `JSON` (TEXT under the hood). `timestamptz` → naive `DateTime` storing UTC; callers are responsible for not mixing in non-UTC datetimes. `daily_queue.date` → `String` ISO-date primary key (SQLite has no proper DATE column). When/if a Supabase mirror is added with full features, the Postgres side can use native types — we'll map at the sync layer.

**Alternatives considered.** Postgres-only via Supabase from day one — rejected by spec (daytime app must be offline-tolerant). Custom TypeDecorator wrappers for UUID — overkill given SQLite stores them as TEXT anyway.

## Schedule for `actions.action` enum and `items.status`

**Context.** Spec describes these as enums but doesn't pick a representation.

**Choice.** Plain `String` columns with values constrained in application code (`Action.action ∈ {'up','down','skip'}`, `Item.status ∈ {'new','analyzed','failed'}`). No DB-level CHECK constraints — easier to evolve.

**Alternatives considered.** SQLAlchemy `Enum` type with strict CHECK — pulled it because evolving values mid-development (e.g. adding `'saved'`) under SQLite means a batch-migration dance. Worth revisiting once values stabilize.

## Supabase optional at phase 0

**Context.** Phase 4 requires Supabase but earlier phases shouldn't fail when credentials are absent.

**Choice.** `Settings.supabase_enabled` returns False when `SUPABASE_URL` or `SUPABASE_KEY` is empty. The worker sync step (phase 4) checks this flag and logs "Supabase sync skipped — no credentials" instead of erroring. Local-first behavior is unaffected.

**Alternatives considered.** Require credentials always — rejected, makes phases 0-3 hard to demo without a Supabase project.
