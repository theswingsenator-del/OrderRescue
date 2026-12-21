"""RAG: retrieve policy chunks relevant to an incident.

Thin layer over tools.search_policies that handles the embedding call.
Keeps the tool itself pure (no API key needed) while this module wires
the embedding provider in.
"""

import logging

from sqlalchemy.ext.asyncio import AsyncSession

from app.llm import get_embedding
from app.tools import search_policies

logger = logging.getLogger(__name__)


async def retrieve_policy_chunks(
    db: AsyncSession,
    query: str,
    top_k: int = 5,
) -> list[dict]:
    """Embed the query and return the top-k policy chunks with source metadata.

    Returns a list of dicts: {chunk_id, source_file, heading, content, score}.
    Returns an empty list if the embedding call fails (the agent can still decide
    without policies — just with lower confidence).
    """
    try:
        embedding = await get_embedding(query)
    except Exception as e:
        logger.warning("Embedding call failed, returning no policy chunks: %s", e)
        return []

    return await search_policies(db, embedding, top_k=top_k)
