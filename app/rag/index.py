"""Build the search index and load it for searching.

How RAG works here, in five steps:
  1. documents.py turns every file in docs/ into text sections.
  2. Each section is cut into small chunks (CHUNK_SIZE characters, CHUNK_OVERLAP shared).
  3. Each chunk is turned into a vector (a list of numbers describing its meaning)
     with the local embedding model BAAI/bge-small-en-v1.5.
  4. Chunks + vectors are saved to index/ (meta.json and vectors.npy).
  5. At runtime the saved index is loaded into an in-memory Qdrant collection;
     a question is embedded the same way and Qdrant returns the closest chunks.

The index is rebuilt automatically when docs/ changes, or by hand:
    python scripts/build_index.py
"""
from __future__ import annotations

import hashlib
import json
import logging
import time
from pathlib import Path

import numpy as np
from fastembed import TextEmbedding
from langchain_text_splitters import RecursiveCharacterTextSplitter
from qdrant_client import QdrantClient, models
from tokenizers import Tokenizer

from app import config
from app.rag.documents import SUPPORTED_SUFFIXES, Section, is_document_file, load_documents

logger = logging.getLogger("rag.index")

COLLECTION = "policies"
META_FILE = "meta.json"
VECTORS_FILE = "vectors.npy"


# --- Step 2: chunking -----------------------------------------------------------
def split_into_chunks(sections: list[Section]) -> list[dict]:
    """Cut sections into overlapping chunks. Each chunk remembers its source."""
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=config.CHUNK_SIZE,
        chunk_overlap=config.CHUNK_OVERLAP,
        separators=["\n\n", ".\n", ". ", "\n", " ", ""],
        keep_separator="end",
    )
    chunks: list[dict] = []
    for section in sections:
        for piece in splitter.split_text(section.text):
            piece = piece.strip()
            if piece:
                chunks.append({
                    "text": piece,
                    "source": section.source,
                    "location": section.location,
                })
    return chunks


def check_token_limits(chunks: list[dict]) -> None:
    """The embedding model accepts at most 512 tokens. Fail loudly if a chunk is longer."""
    tokenizer = Tokenizer.from_pretrained(config.EMBED_MODEL)
    tokenizer.no_truncation()  # count the full length instead of silently cutting
    longest = max(len(tokenizer.encode(chunk["text"]).ids) for chunk in chunks)
    if longest > config.EMBED_MAX_TOKENS:
        raise ValueError(
            f"A chunk has {longest} tokens, the model max is {config.EMBED_MAX_TOKENS}. "
            "Lower CHUNK_SIZE in app/config.py."
        )
    logger.info("Longest chunk: %d of %d tokens", longest, config.EMBED_MAX_TOKENS)


# --- Step 3: embeddings ---------------------------------------------------------
def get_embedder() -> TextEmbedding:
    config.EMBED_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    return TextEmbedding(model_name=config.EMBED_MODEL, cache_dir=str(config.EMBED_CACHE_DIR))


def fingerprint(chunks: list[dict]) -> str:
    """A short hash of the embedding model + all chunk text. Changes when docs change."""
    digest = hashlib.sha256(config.EMBED_MODEL.encode())
    for chunk in chunks:
        digest.update(json.dumps(chunk, sort_keys=True).encode())
    return digest.hexdigest()[:12]


# --- Step 4: build + save -------------------------------------------------------
def build_index(docs_dir: Path = config.DOCS_DIR) -> dict:
    """Read docs, chunk, embed, and save index/meta.json + index/vectors.npy."""
    started = time.time()
    sections = load_documents(docs_dir)
    chunks = split_into_chunks(sections)
    if not chunks:
        raise ValueError(f"No text found in {docs_dir} (are the files scanned images?)")
    check_token_limits(chunks)

    embedder = get_embedder()
    vectors = np.array([v for v in embedder.passage_embed([c["text"] for c in chunks])], dtype=np.float32)

    config.INDEX_DIR.mkdir(parents=True, exist_ok=True)
    meta = {
        "model": config.EMBED_MODEL,
        "fingerprint": fingerprint(chunks),
        "chunk_count": len(chunks),
        "chunks": chunks,
    }
    (config.INDEX_DIR / META_FILE).write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    np.save(config.INDEX_DIR / VECTORS_FILE, vectors)

    elapsed = time.time() - started
    logger.info("Built index: %d chunks from %d sections in %.1fs", len(chunks), len(sections), elapsed)
    return {"chunks": len(chunks), "fingerprint": meta["fingerprint"], "seconds": round(elapsed, 1)}


def index_is_stale() -> bool:
    """True when the index is missing or any file in docs/ is newer than it."""
    meta_path = config.INDEX_DIR / META_FILE
    vectors_path = config.INDEX_DIR / VECTORS_FILE
    if not meta_path.exists() or not vectors_path.exists():
        return True
    index_time = meta_path.stat().st_mtime
    for path in config.DOCS_DIR.iterdir():
        if is_document_file(path) and path.stat().st_mtime > index_time:
            return True
    return False


def ensure_index() -> None:
    """Rebuild the index only when needed (missing or docs changed)."""
    if index_is_stale():
        logger.info("Index missing or outdated, building it now")
        build_index()


# --- Step 5: load + search ------------------------------------------------------
class PolicyIndex:
    """Loaded index: a Qdrant collection in RAM plus the embedding model."""

    def __init__(self, meta: dict, vectors: np.ndarray) -> None:
        self.embedder = get_embedder()
        self.client = QdrantClient(":memory:")
        self.client.create_collection(
            collection_name=COLLECTION,
            vectors_config=models.VectorParams(size=vectors.shape[1], distance=models.Distance.COSINE),
        )
        self.client.upsert(
            collection_name=COLLECTION,
            points=[
                models.PointStruct(id=idx, vector=vector.tolist(), payload=chunk)
                for idx, (chunk, vector) in enumerate(zip(meta["chunks"], vectors), start=1)
            ],
        )

    def search(self, query: str, limit: int = config.SEARCH_LIMIT) -> list[dict]:
        query_vector = next(iter(self.embedder.query_embed(query))).tolist()
        response = self.client.query_points(
            collection_name=COLLECTION, query=query_vector, limit=limit
        )
        return [
            {
                "text": point.payload["text"],
                "source": point.payload["source"],
                "location": point.payload["location"],
                "score": round(float(point.score), 4),
            }
            for point in response.points
        ]


_index: PolicyIndex | None = None


def get_index() -> PolicyIndex:
    """Load the index once per process (reused by every search in this process)."""
    global _index
    if _index is None:
        ensure_index()
        meta = json.loads((config.INDEX_DIR / META_FILE).read_text(encoding="utf-8"))
        vectors = np.load(config.INDEX_DIR / VECTORS_FILE)
        _index = PolicyIndex(meta, vectors)
        logger.info("Loaded index: %d chunks (%s)", len(meta["chunks"]), meta["fingerprint"])
    return _index
