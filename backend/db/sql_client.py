"""Databricks SQL Statement Execution API client.

Wraps POST /api/2.0/sql/statements for executing queries against Delta tables.
Uses parameterized queries for SQL injection safety.
"""

import json
import logging
import time

import httpx

from backend.auth import get_databricks_host, get_headers
from backend.config import CATALOG, SCHEMA, SQL_WAREHOUSE_ID

logger = logging.getLogger(__name__)

# Reusable async client
_client: httpx.AsyncClient | None = None


def _get_client() -> httpx.AsyncClient:
    global _client
    if _client is None:
        _client = httpx.AsyncClient(timeout=60.0)
    return _client


async def execute(
    sql: str,
    params: dict | None = None,
    catalog: str | None = None,
    schema: str | None = None,
) -> list[dict]:
    """Execute a SQL statement and return rows as list of dicts.

    Args:
        sql: SQL statement with optional :param_name placeholders.
        params: Dict of parameter name -> value for parameterized queries.
        catalog: Override default catalog.
        schema: Override default schema.

    Returns:
        List of dicts, one per row, keyed by column name.
    """
    host = get_databricks_host()
    url = f"{host}/api/2.0/sql/statements"

    body: dict = {
        "warehouse_id": SQL_WAREHOUSE_ID,
        "catalog": catalog or CATALOG,
        "schema": schema or SCHEMA,
        "statement": sql,
        "wait_timeout": "30s",
        "disposition": "INLINE",
        "format": "JSON_ARRAY",
    }

    if params:
        # For None values, replace :param with NULL in the SQL statement
        # and exclude from parameters list
        filtered_params = []
        modified_sql = sql
        for k, v in params.items():
            if v is None:
                # Replace :param_name with NULL in SQL
                modified_sql = modified_sql.replace(f":{k}", "NULL")
            else:
                filtered_params.append(
                    {"name": k, "value": str(v), "type": _infer_type(v)}
                )
        body["statement"] = modified_sql
        if filtered_params:
            body["parameters"] = filtered_params

    client = _get_client()
    headers = {**get_headers(), "Content-Type": "application/json"}

    logger.debug("SQL: %s | params: %s", sql, params)

    resp = await client.post(url, json=body, headers=headers)
    data = resp.json()

    status = data.get("status", {}).get("state", "")

    if status == "FAILED":
        error_msg = data.get("status", {}).get("error", {}).get("message", "Unknown SQL error")
        logger.error("SQL execution failed: %s", error_msg)
        raise RuntimeError(f"SQL execution failed: {error_msg}")

    # Handle PENDING/RUNNING — poll until complete
    if status in ("PENDING", "RUNNING"):
        statement_id = data.get("statement_id")
        data = await _poll_statement(client, host, statement_id)

    return _parse_result(data)


async def _poll_statement(
    client: httpx.AsyncClient, host: str, statement_id: str, max_wait: int = 30
) -> dict:
    """Poll a running statement until it completes."""
    url = f"{host}/api/2.0/sql/statements/{statement_id}"
    headers = {**get_headers(), "Content-Type": "application/json"}

    start = time.time()
    while time.time() - start < max_wait:
        resp = await client.get(url, headers=headers)
        data = resp.json()
        state = data.get("status", {}).get("state", "")

        if state == "SUCCEEDED":
            return data
        if state == "FAILED":
            error_msg = data.get("status", {}).get("error", {}).get("message", "Unknown")
            raise RuntimeError(f"SQL execution failed: {error_msg}")

        await _async_sleep(1.0)

    raise TimeoutError(f"Statement {statement_id} did not complete within {max_wait}s")


async def _async_sleep(seconds: float):
    import asyncio
    await asyncio.sleep(seconds)


def _parse_result(data: dict) -> list[dict]:
    """Parse Statement Execution API response into list of dicts."""
    result = data.get("result", {})
    columns = [
        col["name"]
        for col in data.get("manifest", {}).get("schema", {}).get("columns", [])
    ]
    rows = result.get("data_array", [])

    if not columns or not rows:
        return []

    return [dict(zip(columns, row)) for row in rows]


def _infer_type(value) -> str:
    """Infer SQL parameter type from Python value."""
    if isinstance(value, bool):
        return "BOOLEAN"
    if isinstance(value, int):
        return "INT"
    if isinstance(value, float):
        return "DOUBLE"
    return "STRING"
