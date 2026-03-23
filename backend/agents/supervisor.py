"""Multi-Agent Supervisor (MAS) endpoint integration.

Queries the MAS serving endpoint which routes to Genie agents and RAG agent.
Supports SSE streaming for token-by-token responses.
"""

import json
import logging
from collections.abc import AsyncGenerator
from dataclasses import dataclass

import httpx

from backend.auth import get_databricks_host, get_headers
from backend.config import MAS_ENDPOINT

logger = logging.getLogger(__name__)

_client: httpx.AsyncClient | None = None


def _get_client() -> httpx.AsyncClient:
    global _client
    if _client is None:
        _client = httpx.AsyncClient(timeout=120.0)
    return _client


@dataclass
class SupervisorResponse:
    """Complete (non-streaming) response from the supervisor."""

    content: str
    source: str  # 'genie' | 'rag' | 'supervisor'


def _build_messages(
    history: list[dict], user_message: str
) -> list[dict]:
    """Build the messages payload for the MAS endpoint."""
    messages = []
    for msg in history:
        messages.append({
            "role": msg.get("role", "user"),
            "content": msg.get("content", ""),
        })
    messages.append({"role": "user", "content": user_message})
    return messages


async def query_streaming(
    history: list[dict],
    user_message: str,
) -> AsyncGenerator[str, None]:
    """Query the MAS endpoint with streaming (SSE).

    Yields text chunks as they arrive from the supervisor.
    """
    host = get_databricks_host()
    url = f"{host}/serving-endpoints/{MAS_ENDPOINT}/invocations"
    headers = {**get_headers(), "Content-Type": "application/json"}

    messages = _build_messages(history, user_message)
    body = {
        "input": messages,
        "stream": True,
    }

    client = _get_client()
    streamed_items: set[str] = set()

    async with client.stream(
        "POST", url, json=body, headers=headers, timeout=120.0
    ) as response:
        response.raise_for_status()

        async for line in response.aiter_lines():
            if not line.startswith("data:"):
                continue

            data_str = line[5:].strip()
            if data_str == "[DONE]":
                break

            try:
                chunk = json.loads(data_str)
                event_type = chunk.get("type", "")

                # Responses API streaming: text deltas (token-by-token)
                if event_type == "response.output_text.delta":
                    delta = chunk.get("delta", "")
                    if delta:
                        # Track which item IDs we've streamed via deltas
                        item_id = chunk.get("item_id", "")
                        if item_id:
                            streamed_items.add(item_id)
                        yield delta

                # Responses API: complete output items (sub-agent results)
                # Only yield text from items that weren't already streamed via deltas
                elif event_type == "response.output_item.done":
                    item = chunk.get("item", {})
                    item_id = item.get("id", "")
                    if item.get("type") == "message" and item_id not in streamed_items:
                        for part in item.get("content", []):
                            if part.get("type") == "output_text":
                                text = part.get("text", "")
                                if text:
                                    yield text + "\n\n"

                # Chat completions format (fallback)
                elif "choices" in chunk:
                    choices = chunk["choices"]
                    if choices:
                        delta = choices[0].get("delta", {})
                        content = delta.get("content", "")
                        if content:
                            yield content

            except (json.JSONDecodeError, KeyError, IndexError):
                continue


async def query(
    history: list[dict],
    user_message: str,
) -> SupervisorResponse:
    """Query the MAS endpoint (non-streaming).

    Returns the complete response with detected source.
    """
    host = get_databricks_host()
    url = f"{host}/serving-endpoints/{MAS_ENDPOINT}/invocations"
    headers = {**get_headers(), "Content-Type": "application/json"}

    messages = _build_messages(history, user_message)
    body = {"input": messages}

    client = _get_client()
    resp = await client.post(url, json=body, headers=headers)
    resp.raise_for_status()

    data = resp.json()

    # Extract content from response
    content = ""
    choices = data.get("choices", [])
    if choices:
        content = choices[0].get("message", {}).get("content", "")
    elif "output" in data:
        output = data["output"]
        if isinstance(output, list):
            for item in output:
                if item.get("type") == "message":
                    for part in item.get("content", []):
                        if part.get("type") == "output_text":
                            content += part.get("text", "")
        elif isinstance(output, str):
            content = output

    source = detect_source(content)
    return SupervisorResponse(content=content, source=source)


def detect_source(content: str) -> str:
    """Detect which sub-agent produced the response.

    Heuristic based on content patterns:
    - Genie responses often contain SQL, table references, or structured data
    - RAG responses cite documents, SOPs, guidelines
    """
    content_lower = content.lower()

    # Genie indicators
    genie_signals = [
        "select ", "from ", "where ", "group by",
        "revenue", "sales_order", "batch_inspection",
        "territory", "target", "actual",
        "quality_test", "deviation", "capa",
    ]
    genie_score = sum(1 for s in genie_signals if s in content_lower)

    # RAG indicators
    rag_signals = [
        "sop", "standard operating procedure",
        "guideline", "regulation", "document",
        "according to", "as per the", "section",
        "compliance", "protocol",
    ]
    rag_score = sum(1 for s in rag_signals if s in content_lower)

    if genie_score > rag_score and genie_score >= 2:
        return "genie"
    if rag_score > genie_score and rag_score >= 2:
        return "rag"
    return "supervisor"
