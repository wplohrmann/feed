-- Run this once in your Supabase SQL editor before the worker first syncs.
-- Tables mirror api/models.py with Postgres-native types. The local SQLite
-- side stores uuids as TEXT, so we keep the Postgres type as `text` to match
-- without extra casting at the sync layer.

create table if not exists actions (
    id          text primary key,
    item_id     text not null,
    action      text not null check (action in ('up', 'down', 'skip')),
    prose       text,
    session_id  text,
    acted_at    timestamptz not null
);

create index if not exists actions_acted_at_idx on actions (acted_at);
create index if not exists actions_item_id_idx on actions (item_id);

-- Optional: feature mirror for off-laptop analysis.
create table if not exists item_features (
    item_id          text primary key,
    summary          text not null,
    summary_source   text not null,
    topics           jsonb not null default '[]'::jsonb,
    content_type     text not null,
    reading_minutes  int  not null,
    depth            numeric not null,
    novelty          numeric not null,
    quality          numeric not null,
    tone_scores      jsonb not null default '{}'::jsonb,
    dominant_tone    text not null,
    model            text not null,
    generated_at     timestamptz not null
);
