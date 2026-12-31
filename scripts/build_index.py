"""Build the RAG index from docs/ without starting the agent.

Run after adding or editing any file in docs/:
    python scripts/build_index.py
"""
import logging
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.rag.index import build_index  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")

if __name__ == "__main__":
    result = build_index()
    print(
        f"Index ready: {result['chunks']} chunks, fingerprint {result['fingerprint']}, "
        f"took {result['seconds']}s"
    )
