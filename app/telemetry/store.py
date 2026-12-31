"""SQLite store for call transcripts and latency metrics.

The schema lives in schema.sql (two tables: calls and turns).
Every method opens a short-lived connection, so the store is safe to call
from different threads (the logger runs DB calls in a worker thread).
"""
from __future__ import annotations

import json
import logging
import sqlite3
import statistics
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from app import config

logger = logging.getLogger("telemetry.store")

SCHEMA_PATH = Path(__file__).with_name("schema.sql")


def now_iso() -> str:
    """Current UTC time as ISO 8601 text, e.g. 2026-12-28T11:30:00.123456+00:00."""
    return datetime.now(timezone.utc).isoformat()


def percentile(values: list[float], fraction: float) -> float | None:
    """Linear-interpolated percentile, so p95 is always between min and max."""
    if not values:
        return None
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    position = fraction * (len(ordered) - 1)
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    weight = position - lower
    return ordered[lower] * (1 - weight) + ordered[upper] * weight


class CallStore:
    def __init__(self, db_path: Path | str = config.DB_PATH) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))

    @contextmanager
    def _connect(self):
        conn = sqlite3.connect(self.db_path, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = WAL")  # lets the API read while the agent writes
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    # --- writes (used by the agent while a call is running) -------------------
    def create_call(self, room_name: str, started_at: str) -> int:
        with self._connect() as conn:
            cursor = conn.execute(
                "INSERT INTO calls (room_name, started_at) VALUES (?, ?)",
                (room_name, started_at),
            )
            return int(cursor.lastrowid)

    def add_turn(
        self,
        call_id: int,
        turn_index: int,
        role: str,
        text: str,
        created_at: str,
        metrics: dict,
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """INSERT INTO turns
                   (call_id, turn_index, role, text, created_at,
                    e2e_latency, llm_ttft, tts_ttfb, stt_delay, eou_delay, metrics_json)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    call_id,
                    turn_index,
                    role,
                    text,
                    created_at,
                    metrics.get("e2e_latency"),
                    metrics.get("llm_node_ttft"),
                    metrics.get("tts_node_ttfb"),
                    metrics.get("transcription_delay"),
                    metrics.get("end_of_turn_delay"),
                    json.dumps(metrics, default=str),
                ),
            )

    def finish_call(self, call_id: int, ended_at: str, close_reason: str) -> None:
        """Fill in end time, duration and overall latency numbers for the call."""
        with self._connect() as conn:
            call = conn.execute(
                "SELECT started_at FROM calls WHERE id = ?", (call_id,)
            ).fetchone()
            if call is None:
                return

            rows = conn.execute(
                "SELECT turn_index, role, e2e_latency, llm_ttft, tts_ttfb "
                "FROM turns WHERE call_id = ?",
                (call_id,),
            ).fetchall()
            assistant = [r for r in rows if r["role"] == "assistant"]
            e2e = [r["e2e_latency"] for r in assistant if r["e2e_latency"] is not None]
            ttft = [r["llm_ttft"] for r in assistant if r["llm_ttft"] is not None]
            ttfb = [r["tts_ttfb"] for r in assistant if r["tts_ttfb"] is not None]

            started = datetime.fromisoformat(call["started_at"])
            ended = datetime.fromisoformat(ended_at)
            duration = (ended - started).total_seconds()

            conn.execute(
                """UPDATE calls SET
                       ended_at = ?, duration_sec = ?, close_reason = ?, turn_count = ?,
                       avg_e2e_latency = ?, max_e2e_latency = ?, p95_e2e_latency = ?,
                       avg_llm_ttft = ?, avg_tts_ttfb = ?
                   WHERE id = ?""",
                (
                    ended_at,
                    duration,
                    close_reason,
                    len(rows),
                    statistics.fmean(e2e) if e2e else None,
                    max(e2e) if e2e else None,
                    percentile(e2e, 0.95),
                    statistics.fmean(ttft) if ttft else None,
                    statistics.fmean(ttfb) if ttfb else None,
                    call_id,
                ),
            )

    # --- reads (used by the API / UI) -----------------------------------------
    def list_calls(self, limit: int = 100) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM calls ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
            return [dict(r) for r in rows]

    def get_call(self, call_id: int) -> dict | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM calls WHERE id = ?", (call_id,)).fetchone()
            return dict(row) if row else None

    def update_turn_metrics_json(self, call_id: int, turn_index: int, metrics: dict) -> None:
        """Replace one turn's raw metrics JSON (used to add our own-code metrics)."""
        with self._connect() as conn:
            conn.execute(
                "UPDATE turns SET metrics_json = ? WHERE call_id = ? AND turn_index = ?",
                (json.dumps(metrics, default=str), call_id, turn_index),
            )

    def get_turns(self, call_id: int) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                """SELECT turn_index, role, text, created_at, e2e_latency, llm_ttft,
                          tts_ttfb, stt_delay, eou_delay, metrics_json
                   FROM turns WHERE call_id = ? ORDER BY turn_index""",
                (call_id,),
            ).fetchall()
            turns = []
            for row in rows:
                turn = dict(row)
                if isinstance(turn.get("metrics_json"), str):
                    try:
                        turn["metrics_json"] = json.loads(turn["metrics_json"])
                    except ValueError:
                        turn["metrics_json"] = {}
                turns.append(turn)
            return turns


def get_store():
    """Pick the database: Supabase if a secret key is configured, else local SQLite."""
    if config.SUPABASE_SECRET_KEY and config.SUPABASE_URL:
        from app.telemetry.supabase_store import SupabaseStore

        return SupabaseStore(config.SUPABASE_URL, config.SUPABASE_SECRET_KEY)
    return CallStore()
