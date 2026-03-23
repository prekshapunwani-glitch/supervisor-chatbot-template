"""Semantic cache layer using Delta tables + Vector Search.

Caches Q&A pairs with embedding-based similarity lookup to avoid
redundant LLM calls for similar questions.
"""

import json
import logging
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone

import httpx

from backend.auth import get_databricks_host, get_headers
from backend.cache.embeddings import embed_text
from backend.config import (
    CACHE_SIMILARITY_THRESHOLD,
    CACHE_TTL_GENIE_HOURS,
    CACHE_TTL_RAG_HOURS,
    CACHE_TTL_SUPERVISOR_HOURS,
    VS_ENDPOINT_NAME,
    VS_INDEX_NAME,
)
from backend.db import sql_client

logger = logging.getLogger(__name__)

_client: httpx.AsyncClient | None = None


def _get_client() -> httpx.AsyncClient:
    global _client
    if _client is None:
        _client = httpx.AsyncClient(timeout=30.0)
    return _client


@dataclass
class CacheHit:
    """Result from a successful cache lookup."""

    query_text: str
    response_text: str
    response_parts: list | None
    source: str
    similarity: float


async def lookup(query_text: str) -> CacheHit | None:
    """Check the semantic cache for a similar question.

    1. Embed the query text
    2. Search the Vector Search index for nearest neighbor
    3. If similarity > threshold and entry not expired, return cached response

    Returns:
        CacheHit if a valid cached response was found, None otherwise.
    """
    try:
        embedding = await embed_text(query_text)
    except Exception:
        logger.warning("Failed to embed query for cache lookup", exc_info=True)
        return None

    try:
        host = get_databricks_host()
        url = f"{host}/api/2.0/vector-search/indexes/{VS_INDEX_NAME}/query"

        client = _get_client()
        headers = {**get_headers(), "Content-Type": "application/json"}

        resp = await client.post(
            url,
            json={
                "query_vector": embedding,
                "columns": [
                    "id",
                    "query_text",
                    "response_text",
                    "response_parts",
                    "source",
                    "created_at",
                    "ttl_hours",
                    "hit_count",
                ],
                "num_results": 1,
            },
            headers=headers,
        )
        resp.raise_for_status()
        data = resp.json()

    except Exception:
        logger.warning("Vector Search query failed", exc_info=True)
        return None

    # Parse results
    result = data.get("result", {})
    columns = [col["name"] for col in result.get("manifest", {}).get("columns", [])]
    rows = result.get("data_array", [])

    if not rows:
        logger.debug("Cache MISS: no results from Vector Search")
        return None

    row = dict(zip(columns, rows[0]))
    score = float(row.get("score", 0))

    if score < CACHE_SIMILARITY_THRESHOLD:
        logger.debug("Cache MISS: similarity %.3f < threshold %.3f", score, CACHE_SIMILARITY_THRESHOLD)
        return None

    # Check TTL expiration
    created_at = row.get("created_at", "")
    ttl_hours = int(row.get("ttl_hours", 24))

    if _is_expired(created_at, ttl_hours):
        logger.debug("Cache MISS: entry expired (created_at=%s, ttl=%dh)", created_at, ttl_hours)
        return None

    # Cache HIT - increment hit count asynchronously
    cache_id = row["id"]
    try:
        await sql_client.execute(
            "UPDATE qa_cache SET hit_count = hit_count + 1 WHERE id = :id",
            {"id": cache_id},
        )
    except Exception:
        logger.warning("Failed to increment cache hit_count", exc_info=True)

    # Parse response_parts if present
    response_parts = None
    if row.get("response_parts"):
        try:
            response_parts = json.loads(row["response_parts"])
        except (json.JSONDecodeError, TypeError):
            pass

    logger.info("Cache HIT: similarity=%.3f, source=%s, id=%s", score, row.get("source"), cache_id)

    return CacheHit(
        query_text=row.get("query_text", ""),
        response_text=row.get("response_text", ""),
        response_parts=response_parts,
        source="cache",
        similarity=score,
    )


async def write(
    query_text: str,
    response_text: str,
    response_parts: list | None,
    source: str,
) -> None:
    """Write a Q&A pair to the semantic cache.

    1. Embed the query text
    2. Determine TTL based on source
    3. INSERT into qa_cache table
    4. Trigger Vector Search index sync
    """
    try:
        embedding = await embed_text(query_text)
    except Exception:
        logger.warning("Failed to embed query for cache write", exc_info=True)
        return

    ttl_hours = _get_ttl(source)
    cache_id = str(uuid.uuid4())
    parts_json = json.dumps(response_parts) if response_parts else None
    embedding_str = "[" + ",".join(str(v) for v in embedding) + "]"

    try:
        await sql_client.execute(
            """
            INSERT INTO qa_cache
              (id, query_text, query_embedding, response_text, response_parts,
               source, created_at, ttl_hours, hit_count)
            VALUES
              (:id, :query_text, CAST(:embedding AS ARRAY<DOUBLE>),
               :response_text, :response_parts, :source,
               current_timestamp(), :ttl_hours, 0)
            """,
            {
                "id": cache_id,
                "query_text": query_text,
                "embedding": embedding_str,
                "response_text": response_text,
                "response_parts": parts_json,
                "source": source,
                "ttl_hours": ttl_hours,
            },
        )
        logger.info("Cache WRITE: id=%s, source=%s, ttl=%dh", cache_id, source, ttl_hours)
    except Exception:
        logger.warning("Failed to write to cache", exc_info=True)
        return

    # Trigger VS index sync (fire-and-forget)
    await _trigger_index_sync()


async def _trigger_index_sync() -> None:
    """Trigger a Vector Search index sync."""
    try:
        host = get_databricks_host()
        url = f"{host}/api/2.0/vector-search/indexes/{VS_INDEX_NAME}/sync"

        client = _get_client()
        headers = {**get_headers(), "Content-Type": "application/json"}

        await client.post(url, headers=headers)
        logger.debug("VS index sync triggered")
    except Exception:
        logger.debug("VS index sync trigger failed (non-critical)", exc_info=True)


def _get_ttl(source: str) -> int:
    """Determine cache TTL based on response source."""
    if source == "genie":
        return CACHE_TTL_GENIE_HOURS
    if source == "rag":
        return CACHE_TTL_RAG_HOURS
    return CACHE_TTL_SUPERVISOR_HOURS


def _is_expired(created_at_str: str, ttl_hours: int) -> bool:
    """Check if a cache entry has expired."""
    if not created_at_str:
        return True
    try:
        # Parse various datetime formats from Databricks SQL
        for fmt in ("%Y-%m-%dT%H:%M:%S.%fZ", "%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S"):
            try:
                created = datetime.strptime(created_at_str, fmt).replace(tzinfo=timezone.utc)
                break
            except ValueError:
                continue
        else:
            return True

        now = datetime.now(timezone.utc)
        age_hours = (now - created).total_seconds() / 3600
        return age_hours > ttl_hours
    except Exception:
        return True
