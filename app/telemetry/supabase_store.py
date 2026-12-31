"""Store calls in Supabase Postgres through its REST API (PostgREST).

Used when SUPABASE_SECRET_KEY is set (needed on LiveKit Cloud, where the container's
disk is temporary). It has the same methods as CallStore (SQLite), so the rest of
the app does not care which one is in use.

Tables are created once in the Supabase SQL editor with supabase/schema.sql.
"""
from __future__ import annotations

import logging
import statistics
from datetime import datetime

import httpx

from app.telemetry.store import percentile

logger = logging.getLogger("telemetry.supabase")

TIMEOUT_SEC = 10.0


class SupabaseStore:
    def __init__(
        self, url: str, secret_key: str, transport: httpx.BaseTransport | None = None
    ) -> None:
        self._base = url.rstrip("/") + "/rest/v1"
        self._headers = {
            "apikey": secret_key,
            "Authorization": f"Bearer {secret_key}",
            "Content-Type": "application/json",
        }
        self._transport = transport  # tests can pass a fake transport

    def _request(self, method: str, path: str, **kwargs) -> httpx.Response:
        with httpx.Client(
            timeout=TIMEOUT_SEC, headers=self._headers, transport=self._transport
        ) as client:
            response = client.request(method, f"{self._base}{path}", **kwargs)
            response.raise_for_status()
            return response

    # --- writes -----------------------------------------------------------------
    def create_call(self, room_name: str, started_at: str) -> int:
        response = self._request(
            "POST",
            "/calls",
            json={"room_name": room_name, "started_at": started_at},
            headers={"Prefer": "return=representation"},
        )
        return int(response.json()[0]["id"])

    def add_turn(
        self,
        call_id: int,
        turn_index: int,
        role: str,
        text: str,
        created_at: str,
        metrics: dict,
    ) -> None:
        self._request(
            "POST",
            "/turns",
            json={
                "call_id": call_id,
                "turn_index": turn_index,
                "role": role,
                "text": text,
                "created_at": created_at,
                "e2e_latency": metrics.get("e2e_latency"),
                "llm_ttft": metrics.get("llm_node_ttft"),
                "tts_ttfb": metrics.get("tts_node_ttfb"),
                "stt_delay": metrics.get("transcription_delay"),
                "eou_delay": metrics.get("end_of_turn_delay"),
                "metrics_json": metrics,
            },
        )

    def finish_call(self, call_id: int, ended_at: str, close_reason: str) -> None:
        calls = self._request(
            "GET", "/calls", params={"id": f"eq.{call_id}", "select": "started_at"}
        ).json()
        if not calls:
            return
        rows = self._request(
            "GET",
            "/turns",
            params={
                "call_id": f"eq.{call_id}",
                "select": "role,e2e_latency,llm_ttft,tts_ttfb",
            },
        ).json()

        assistant = [r for r in rows if r["role"] == "assistant"]
        e2e = [r["e2e_latency"] for r in assistant if r["e2e_latency"] is not None]
        ttft = [r["llm_ttft"] for r in assistant if r["llm_ttft"] is not None]
        ttfb = [r["tts_ttfb"] for r in assistant if r["tts_ttfb"] is not None]

        started = datetime.fromisoformat(calls[0]["started_at"])
        ended = datetime.fromisoformat(ended_at)
        duration = (ended - started).total_seconds()

        self._request(
            "PATCH",
            "/calls",
            params={"id": f"eq.{call_id}"},
            json={
                "ended_at": ended_at,
                "duration_sec": duration,
                "close_reason": close_reason,
                "turn_count": len(rows),
                "avg_e2e_latency": statistics.fmean(e2e) if e2e else None,
                "max_e2e_latency": max(e2e) if e2e else None,
                "p95_e2e_latency": percentile(e2e, 0.95),
                "avg_llm_ttft": statistics.fmean(ttft) if ttft else None,
                "avg_tts_ttfb": statistics.fmean(ttfb) if ttfb else None,
            },
        )

    # --- reads ------------------------------------------------------------------
    def list_calls(self, limit: int = 100) -> list[dict]:
        return self._request(
            "GET", "/calls", params={"select": "*", "order": "id.desc", "limit": limit}
        ).json()

    def get_call(self, call_id: int) -> dict | None:
        rows = self._request(
            "GET", "/calls", params={"select": "*", "id": f"eq.{call_id}"}
        ).json()
        return rows[0] if rows else None

    def update_turn_metrics_json(self, call_id: int, turn_index: int, metrics: dict) -> None:
        """Replace one turn's raw metrics JSON (used to add our own-code metrics)."""
        self._request(
            "PATCH",
            "/turns",
            params={"call_id": f"eq.{call_id}", "turn_index": f"eq.{turn_index}"},
            json={"metrics_json": metrics},
        )

    def get_turns(self, call_id: int) -> list[dict]:
        return self._request(
            "GET",
            "/turns",
            params={
                "select": "turn_index,role,text,created_at,e2e_latency,llm_ttft,tts_ttfb,stt_delay,eou_delay,metrics_json",
                "call_id": f"eq.{call_id}",
                "order": "turn_index.asc",
            },
        ).json()
