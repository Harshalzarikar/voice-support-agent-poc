"""Our own code-level timing helpers.

Tools wrap their work in `measure_tool(name)`. CallLogger collects the durations with
`pop_tool_calls()` and saves them in the turn's `metrics_json.own` object, so the
dashboard can show metrics measured by our code alongside LiveKit SDK metrics.
"""
from __future__ import annotations

import threading
import time
from contextlib import contextmanager

_lock = threading.Lock()
_tool_calls: list[dict] = []


@contextmanager
def measure_tool(name: str):
    """Time one tool execution in milliseconds and remember it for the current turn."""
    started = time.perf_counter()
    try:
        yield
    finally:
        elapsed_ms = round((time.perf_counter() - started) * 1000, 1)
        with _lock:
            _tool_calls.append({"name": name, "ms": elapsed_ms})


def pop_tool_calls() -> list[dict]:
    """Return and clear the tool calls recorded since the last pop."""
    with _lock:
        calls = list(_tool_calls)
        _tool_calls.clear()
        return calls
