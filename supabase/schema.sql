-- Supabase (Postgres) tables for call transcripts and latency.
-- Run this once in the Supabase dashboard: SQL Editor -> New query -> paste -> Run.
-- Same columns as app/telemetry/schema.sql (the SQLite version).

create table if not exists public.calls (
    id               bigint generated always as identity primary key,
    room_name        text not null,
    started_at       timestamptz not null,
    ended_at         timestamptz,
    duration_sec     double precision,
    close_reason     text,
    turn_count       integer not null default 0,
    avg_e2e_latency  double precision,
    max_e2e_latency  double precision,
    p95_e2e_latency  double precision,
    avg_llm_ttft     double precision,
    avg_tts_ttfb     double precision
);

create table if not exists public.turns (
    id               bigint generated always as identity primary key,
    call_id          bigint not null references public.calls(id) on delete cascade,
    turn_index       integer not null,
    role             text not null check (role in ('user', 'assistant')),
    text             text,
    created_at       timestamptz not null,
    e2e_latency      double precision,
    llm_ttft         double precision,
    tts_ttfb         double precision,
    stt_delay        double precision,
    eou_delay        double precision,
    metrics_json     jsonb
);

create index if not exists idx_turns_call on public.turns (call_id, turn_index);

-- Row Level Security: with RLS on and no policies, only a SECRET key
-- (used by the agent server-side) can read or write these tables.
-- The publishable key cannot read call transcripts.
alter table public.calls enable row level security;
alter table public.turns enable row level security;
