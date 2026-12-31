"""One place for every setting: paths, model names, and environment variables.

If something needs changing (a model name, the chunk size, the database path),
this is the only file to edit.
"""
import os
from pathlib import Path

from dotenv import load_dotenv

# Project root = the folder that contains app/, prompt.md, docs/, agent.py
ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

# --- Files and folders -------------------------------------------------------
DOCS_DIR = ROOT / "docs"                 # all policy documents (PDF, Word, Excel, images)
PROMPT_PATH = ROOT / "prompt.md"         # all instructions and spoken words
INDEX_DIR = ROOT / "index"               # saved vectors + chunk metadata for RAG
EMBED_CACHE_DIR = ROOT / ".fastembed_cache"
LOG_PATH = ROOT / "agent.log"
DB_PATH = Path(os.getenv("CALLS_DB_PATH", str(ROOT / "calls.db")))

# --- RAG (retrieval) settings ------------------------------------------------
EMBED_MODEL = "BAAI/bge-small-en-v1.5"   # local embedding model (384-dim vectors)
EMBED_MAX_TOKENS = 512                   # max input length the embedding model accepts
CHUNK_SIZE = 600                         # characters per chunk
CHUNK_OVERLAP = 100                      # characters shared between neighbouring chunks
SEARCH_LIMIT = 3                         # how many chunks to give the LLM per question

# --- Voice pipeline models (served through LiveKit Inference) ----------------
STT_MODEL = "deepgram/nova-3:multi"      # hears non-English speech so it can be refused
LLM_MODEL = "openai/gpt-4.1-mini"
TTS_MODEL = "cartesia/sonic-3"

# --- External services -------------------------------------------------------
SUPABASE_EDGE_URL = os.getenv("SUPABASE_EDGE_URL", "")
SUPABASE_PUBLISHABLE_KEY = os.getenv("SUPABASE_PUBLISHABLE_KEY", "")

# Supabase project URL, e.g. https://<project-ref>.supabase.co
SUPABASE_URL = os.getenv("SUPABASE_URL") or (
    SUPABASE_EDGE_URL.split("/functions/")[0] if "/functions/" in SUPABASE_EDGE_URL else ""
)
# A SECRET key (service role) lets the agent write call data to Supabase tables.
# Leave it empty to store calls in the local SQLite file (calls.db) instead.
SUPABASE_SECRET_KEY = (
    os.getenv("SUPABASE_SECRET_KEY") or os.getenv("SUPABASE_SERVICE_ROLE_KEY") or ""
)
