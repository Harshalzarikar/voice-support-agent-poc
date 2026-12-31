"""Tool: search the store's policy documents (RAG)."""
import logging

from livekit.agents import RunContext, function_tool

from app.rag.search import search_policies
from app.telemetry.own_metrics import measure_tool

logger = logging.getLogger("tools.knowledge")


@function_tool
async def search_knowledge_base(context: RunContext, query: str) -> str:
    """Search the store's documents: policies, FAQs and product catalog. Use this for any
    question about orders, shipping, delivery, returns, refunds, exchanges, warranty,
    gift cards, installation, bulk orders, or product price, stock, colours and
    delivery areas. Put the caller's question in `query`."""
    try:
        with measure_tool("search_knowledge_base"):
            hits = await search_policies(query)
    except Exception as exc:
        logger.error("Policy search failed for %r: %s", query, exc)
        return "unable to search policies right now"

    if not hits:
        return "No matching policy information found."

    logger.info(
        "search_knowledge_base(%r) -> %s",
        query,
        ", ".join(f"{h['source']} ({h['location']}) {h['score']:.2f}" for h in hits),
    )
    # Give every chunk its source so the answer can be traced back (and shown in logs).
    return "\n\n".join(
        f"[{i}] Source: {hit['source']} ({hit['location']})\n{hit['text']}"
        for i, hit in enumerate(hits, start=1)
    )
