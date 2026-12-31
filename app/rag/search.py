"""Search the policy index without blocking the voice call."""
import asyncio

from app import config
from app.rag.index import get_index


def search_policies_sync(query: str, limit: int = config.SEARCH_LIMIT) -> list[dict]:
    """Return up to `limit` policy passages, best match first."""
    return get_index().search(query, limit)


async def search_policies(query: str, limit: int = config.SEARCH_LIMIT) -> list[dict]:
    """Async version: embedding + search run in a worker thread so audio never stutters."""
    return await asyncio.to_thread(search_policies_sync, query, limit)
