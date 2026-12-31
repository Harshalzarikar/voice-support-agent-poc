"""Print the own-code metrics (turns.metrics_json.own) from the database.

Prints the own-code metrics saved per assistant turn, for quick verification
without the dashboard.

Usage (from the project root):
    python scripts/show_own_metrics.py          # last 5 calls
    python scripts/show_own_metrics.py 12       # one call id

Uses whichever store the app uses: Supabase when SUPABASE_SECRET_KEY is set
in .env, otherwise the local SQLite calls.db.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.telemetry.store import get_store  # noqa: E402


def show_call(store, call_id: int) -> None:
    call = store.get_call(call_id)
    if call is None:
        print(f"call {call_id}: not found")
        return
    turns = store.get_turns(call_id)
    print(f"=== Call #{call_id} | started {call.get('started_at')} | turns={len(turns)} ===")
    for turn in turns:
        if turn.get("role") != "assistant":
            continue
        metrics = turn.get("metrics_json") or {}
        if isinstance(metrics, str):
            try:
                metrics = json.loads(metrics)
            except ValueError:
                metrics = {}
        own = metrics.get("own")
        print(f"  turn {turn.get('turn_index')}: own = {json.dumps(own)}")
    print()


def main() -> None:
    store = get_store()
    if len(sys.argv) > 1:
        show_call(store, int(sys.argv[1]))
        return
    for call in store.list_calls(limit=5):
        show_call(store, int(call["id"]))


if __name__ == "__main__":
    main()
