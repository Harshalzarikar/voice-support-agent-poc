"""Tool: look up an order's status from the Supabase Edge Function."""
import logging
import re

import httpx
from livekit.agents import RunContext, function_tool

from app import config
from app.telemetry.own_metrics import measure_tool

logger = logging.getLogger("tools.order_status")

REQUEST_TIMEOUT_SEC = 5.0

# One HTTP client per agent process. It keeps connections open between tool calls,
# so later order lookups skip the DNS + TLS handshake (saves ~300 ms per call).
_client: httpx.AsyncClient | None = None


def get_client() -> httpx.AsyncClient:
    global _client
    if _client is None or _client.is_closed:
        _client = httpx.AsyncClient(
            timeout=REQUEST_TIMEOUT_SEC,
            headers={
                "apikey": config.SUPABASE_PUBLISHABLE_KEY,
                "Content-Type": "application/json",
            },
        )
    return _client


async def close_client() -> None:
    """Close the shared HTTP client when the agent shuts down."""
    global _client
    if _client is not None and not _client.is_closed:
        await _client.aclose()
    _client = None


async def _fetch_order_status(order_id: str) -> str:
    """Call the order service. Return a plain fact, never an exception."""
    if not config.SUPABASE_EDGE_URL:
        logger.error("SUPABASE_EDGE_URL is not set")
        return "unable to check order status right now"

    try:
        response = await get_client().post(
            config.SUPABASE_EDGE_URL, json={"order_id": order_id}
        )
        response.raise_for_status()
        return response.json().get("status", "order not found")
    except Exception as exc:
        logger.error("Order service failed for order %r: %s", order_id, exc)
        return "unable to check order status right now"


@function_tool
async def get_order_status(context: RunContext, order_id: str) -> str:
    """Get the current status of a customer order by its order number (for example 105).
    Use this whenever the caller asks about the status of an order."""
    # Keep only digits: "105", "order 105", "one zero five" handled by the LLM -> "105".
    clean_id = re.sub(r"\D", "", str(order_id))
    if not clean_id:
        return "order not found"

    with measure_tool("get_order_status"):
        status = await _fetch_order_status(clean_id)
    logger.info("get_order_status(%r) -> %r", clean_id, status)
    return status
