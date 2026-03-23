"""Embedding generation via Databricks Foundation Model API."""

import logging

import httpx

from backend.auth import get_databricks_host, get_headers
from backend.config import EMBEDDING_ENDPOINT

logger = logging.getLogger(__name__)

_client: httpx.AsyncClient | None = None


def _get_client() -> httpx.AsyncClient:
    global _client
    if _client is None:
        _client = httpx.AsyncClient(timeout=30.0)
    return _client


async def embed_text(text: str) -> list[float]:
    """Generate an embedding vector for the given text.

    Uses the Databricks Foundation Model API (BGE-large-en, 1024 dimensions).

    Args:
        text: The text to embed.

    Returns:
        List of floats representing the embedding vector.
    """
    host = get_databricks_host()
    url = f"{host}/serving-endpoints/{EMBEDDING_ENDPOINT}/invocations"

    client = _get_client()
    headers = {**get_headers(), "Content-Type": "application/json"}

    resp = await client.post(
        url,
        json={"input": [text]},
        headers=headers,
    )
    resp.raise_for_status()

    data = resp.json()

    # Foundation Model API returns: {"data": [{"embedding": [...], "index": 0}]}
    embeddings = data.get("data", [])
    if not embeddings:
        raise ValueError("No embedding returned from Foundation Model API")

    return embeddings[0]["embedding"]
