-- One row per call (one voice session).
CREATE TABLE IF NOT EXISTS calls (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    room_name        TEXT NOT NULL,
    started_at       TEXT NOT NULL,          -- ISO 8601 UTC
    ended_at         TEXT,
    duration_sec     REAL,
    close_reason     TEXT,
    turn_count       INTEGER NOT NULL DEFAULT 0,
    avg_e2e_latency  REAL,                   -- seconds, average over assistant turns
    max_e2e_latency  REAL,                   -- seconds, slowest assistant turn
    p95_e2e_latency  REAL,                   -- seconds, 95th percentile of assistant turns
    avg_llm_ttft     REAL,                   -- seconds, average LLM time to first token
    avg_tts_ttfb     REAL                    -- seconds, average TTS time to first audio byte
);

-- One row per message (user or assistant) in a call.
CREATE TABLE IF NOT EXISTS turns (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    call_id          INTEGER NOT NULL REFERENCES calls(id) ON DELETE CASCADE,
    turn_index       INTEGER NOT NULL,       -- 0, 1, 2, ... in the order they happened
    role             TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
    text             TEXT,
    created_at       TEXT NOT NULL,          -- ISO 8601 UTC
    e2e_latency      REAL,                   -- assistant: user stopped speaking -> agent started replying
    llm_ttft         REAL,                   -- assistant: LLM time to first token
    tts_ttfb         REAL,                   -- assistant: TTS time to first audio byte
    stt_delay        REAL,                   -- user: time to get the transcript
    eou_delay        REAL,                   -- user: time to decide the turn ended
    metrics_json     TEXT                    -- raw metrics from LiveKit as JSON (safety net)
);

CREATE INDEX IF NOT EXISTS idx_turns_call ON turns(call_id, turn_index);
