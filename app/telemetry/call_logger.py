"""Listens to LiveKit session events and saves each call to the database.

How it works:
  - LiveKit emits "conversation_item_added" for every finished user or assistant
    message. The message carries `.metrics` with LiveKit's per-turn latency numbers.
  - We also measure our own code-level metrics: user_state_changed (caller stops
    speaking) -> agent_state_changed (agent starts speaking) gives our own e2e
    latency, and tools record their own duration (own_metrics.measure_tool).
    Our numbers are stored under metrics_json["own"] next to LiveKit's raw metrics.
  - LiveKit emits "close" when the call ends.
  - LiveKit event callbacks must be plain (non-async) functions and must never block
    the call, so each callback just drops a small dict into an asyncio.Queue.
  - One background task takes dicts off the queue and writes them to the store in a
    worker thread. A database problem is logged and swallowed: logging must never
    break a live conversation.

Usage (inside the agent entrypoint):
    call_logger = CallLogger(session, room_name=ctx.room.name)
    ctx.add_shutdown_callback(call_logger.finish)
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone

from livekit.agents import llm

from app.telemetry.own_metrics import pop_tool_calls
from app.telemetry.store import CallStore, get_store, now_iso

logger = logging.getLogger("telemetry")

FLUSH_TIMEOUT_SEC = 10.0


def _created_at(item) -> str:
    """Turn the message timestamp (unix seconds) into ISO 8601 UTC."""
    stamp = getattr(item, "created_at", None)
    if stamp is None:
        return now_iso()
    return datetime.fromtimestamp(stamp, timezone.utc).isoformat()


class CallLogger:
    def __init__(self, session, room_name: str, store: CallStore | None = None) -> None:
        self._store = store or get_store()
        self._room_name = room_name
        self._queue: asyncio.Queue[dict] = asyncio.Queue()
        self._call_id: int | None = None
        self._next_turn_index = 0
        self._close_requested = False
        self._finished = asyncio.Event()

        # own-code metrics state
        self._turn_metrics: dict[int, dict] = {}      # turn_index -> full metrics dict
        self._last_assistant_turn_index: int | None = None
        self._last_user_stop_at: float | None = None  # unix seconds
        self._own_e2e_turns: set[int] = set()

        # "start" goes in first, so the call row exists before any turn row.
        self._queue.put_nowait({"kind": "start", "started_at": now_iso()})

        session.on("conversation_item_added", self._on_item)
        session.on("close", self._on_close)
        session.on("user_state_changed", self._on_user_state)
        session.on("agent_state_changed", self._on_agent_state)
        self._worker: asyncio.Task | None = None

    def _ensure_worker(self) -> None:
        """Start the background writer task once, inside the running event loop."""
        if self._worker is None:
            self._worker = asyncio.create_task(self._run(), name="CallLogger.worker")

    # --- LiveKit event callbacks (sync, never block) --------------------------
    def _on_item(self, ev) -> None:
        item = ev.item
        if not isinstance(item, llm.ChatMessage) or item.role not in ("user", "assistant"):
            return  # skip handoffs, tool calls, system messages
        self._ensure_worker()

        metrics = dict(item.metrics or {}) #
        turn_index = self._next_turn_index
        self._next_turn_index += 1

        if item.role == "assistant":
            # Tool calls run before the assistant message is produced; attach our own
            # tool timing to this turn under metrics["own"].
            tools = pop_tool_calls()
            metrics["own"] = {
                "tool_latency_ms": round(sum(t["ms"] for t in tools), 1),
                "tools": tools,
            }
            self._last_assistant_turn_index = turn_index
            self._turn_metrics[turn_index] = metrics

        self._queue.put_nowait({
            "kind": "turn",
            "turn_index": turn_index,
            "role": item.role,
            "text": item.text_content or "",
            "created_at": _created_at(item),
            "metrics": metrics,
        })

    def _on_user_state(self, ev) -> None:
        """Our own timestamp: the caller stopped speaking (old=speaking -> listening)."""
        if ev.old_state == "speaking" and ev.new_state == "listening":
            stamp = ev.speech_timestamp if ev.speech_timestamp is not None else ev.created_at
            self._last_user_stop_at = stamp

    def _on_agent_state(self, ev) -> None:
        """Our own e2e latency: caller stopped speaking -> agent started speaking."""
        if ev.new_state != "speaking" or ev.old_state == "speaking":
            return
        turn_index = self._last_assistant_turn_index
        if (
            turn_index is None
            or self._last_user_stop_at is None
            or turn_index in self._own_e2e_turns
        ):
            return  # greeting (no user turn) or already computed for this reply
        own_e2e = round(max(0.0, ev.created_at - self._last_user_stop_at), 4)
        self._own_e2e_turns.add(turn_index)
        self._ensure_worker()
        self._queue.put_nowait({
            "kind": "own_metrics",
            "turn_index": turn_index,
            "own": {"e2e_latency": own_e2e},
        })

    def _on_close(self, ev) -> None:
        reason = getattr(ev, "reason", None)
        # CloseReason is an enum; save its plain value ("participant_disconnected").
        reason_text = getattr(reason, "value", None) or str(reason or "unknown")
        asyncio.create_task(self.finish(reason_text))

    # --- called by the agent on shutdown (awaited) ----------------------------
    async def finish(self, reason: str = "shutdown") -> None:
        """Ask the worker to close the call row, and wait until everything is saved."""
        self._ensure_worker()
        if not self._close_requested:
            self._close_requested = True
            self._queue.put_nowait({"kind": "close", "reason": reason})
        try:
            await asyncio.wait_for(self._finished.wait(), timeout=FLUSH_TIMEOUT_SEC)
        except asyncio.TimeoutError:
            logger.warning("Timed out waiting for call telemetry to flush")

    # --- background worker ------------------------------------------------------
    async def _run(self) -> None:
        while True:
            event = await self._queue.get()
            try:
                await self._save(event)
            except Exception:
                logger.exception("Failed to save telemetry event %s", event.get("kind"))
            finally:
                self._queue.task_done()
            if event["kind"] == "close":
                break
        self._finished.set()

    async def _save(self, event: dict) -> None:
        if event["kind"] == "start":
            self._call_id = await asyncio.to_thread(
                self._store.create_call, self._room_name, event["started_at"]
            )
        elif event["kind"] == "turn":
            if self._call_id is None:
                raise RuntimeError("turn arrived before call row was created")
            await asyncio.to_thread(
                self._store.add_turn,
                self._call_id,
                event["turn_index"],
                event["role"],
                event["text"],
                event["created_at"],
                event["metrics"],
            )
        elif event["kind"] == "own_metrics":
            if self._call_id is None:
                return
            metrics = self._turn_metrics.get(event["turn_index"])
            if metrics is None:
                return
            metrics.setdefault("own", {}).update(event["own"])
            await asyncio.to_thread(
                self._store.update_turn_metrics_json,
                self._call_id,
                event["turn_index"],
                metrics,
            )
        elif event["kind"] == "close":
            if self._call_id is not None:
                await asyncio.to_thread(
                    self._store.finish_call, self._call_id, now_iso(), event["reason"]
                )
                logger.info(
                    "Call %s saved (%d turns, room=%s)",
                    self._call_id,
                    self._next_turn_index,
                    self._room_name,
                )
