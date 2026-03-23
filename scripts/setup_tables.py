"""One-time setup script: create Delta tables and Vector Search index.

This script creates the required Delta tables for chat history and semantic
cache, plus a Vector Search index for cache similarity lookups.

Usage:
    # Set your configuration via environment variables or CLI args:
    python scripts/setup_tables.py \\
        --profile YOUR_CLI_PROFILE \\
        --catalog YOUR_CATALOG \\
        --schema YOUR_SCHEMA \\
        --warehouse-id YOUR_WAREHOUSE_ID \\
        --vs-endpoint YOUR_VS_ENDPOINT_NAME

    # Or use environment variables:
    DATABRICKS_CONFIG_PROFILE=my-profile \\
    CATALOG=my_catalog \\
    SCHEMA=my_schema \\
    SQL_WAREHOUSE_ID=abc123 \\
    VS_ENDPOINT_NAME=my-vs-endpoint \\
    python scripts/setup_tables.py
"""

import argparse
import os
import sys

from databricks.sdk import WorkspaceClient


def parse_args():
    parser = argparse.ArgumentParser(
        description="Create Delta tables and Vector Search index for Supervisor Chatbot"
    )
    parser.add_argument(
        "--profile",
        default=os.getenv("DATABRICKS_CONFIG_PROFILE", ""),
        help="Databricks CLI profile name (or set DATABRICKS_CONFIG_PROFILE)",
    )
    parser.add_argument(
        "--catalog",
        default=os.getenv("CATALOG", ""),
        help="Unity Catalog catalog name (or set CATALOG env var)",
    )
    parser.add_argument(
        "--schema",
        default=os.getenv("SCHEMA", ""),
        help="Unity Catalog schema name (or set SCHEMA env var)",
    )
    parser.add_argument(
        "--warehouse-id",
        default=os.getenv("SQL_WAREHOUSE_ID", ""),
        help="SQL Warehouse ID (or set SQL_WAREHOUSE_ID env var)",
    )
    parser.add_argument(
        "--vs-endpoint",
        default=os.getenv("VS_ENDPOINT_NAME", ""),
        help="Vector Search endpoint name (or set VS_ENDPOINT_NAME env var)",
    )
    parser.add_argument(
        "--skip-vs-index",
        action="store_true",
        help="Skip Vector Search index creation (create tables only)",
    )
    return parser.parse_args()


def validate_args(args):
    missing = []
    if not args.catalog:
        missing.append("--catalog / CATALOG")
    if not args.schema:
        missing.append("--schema / SCHEMA")
    if not args.warehouse_id:
        missing.append("--warehouse-id / SQL_WAREHOUSE_ID")
    if not args.skip_vs_index and not args.vs_endpoint:
        missing.append("--vs-endpoint / VS_ENDPOINT_NAME (or use --skip-vs-index)")
    if missing:
        print(f"ERROR: Missing required configuration: {', '.join(missing)}")
        print("Run with --help for usage information.")
        sys.exit(1)


def get_client(profile: str) -> WorkspaceClient:
    if profile:
        return WorkspaceClient(profile=profile)
    return WorkspaceClient()


def execute_sql(w: WorkspaceClient, warehouse_id: str, catalog: str, schema: str, sql: str) -> None:
    """Execute a SQL statement via Statement Execution API."""
    print(f"  Executing: {sql.strip()[:80]}...")
    resp = w.statement_execution.execute_statement(
        warehouse_id=warehouse_id,
        catalog=catalog,
        schema=schema,
        statement=sql,
        wait_timeout="30s",
    )
    status = resp.status
    if status and status.state:
        state_str = status.state.value if hasattr(status.state, "value") else str(status.state)
        if state_str == "FAILED":
            print(f"  ERROR: {status.error}")
            sys.exit(1)
    print("  OK")


def create_tables(w: WorkspaceClient, warehouse_id: str, catalog: str, schema: str) -> None:
    """Create conversation history and cache tables."""
    print("\n=== Creating Delta Tables ===\n")

    tables = [
        """
        CREATE TABLE IF NOT EXISTS chat_users (
            id STRING NOT NULL,
            email STRING,
            created_at TIMESTAMP
        ) USING DELTA
        """,
        """
        CREATE TABLE IF NOT EXISTS chat_sessions (
            id STRING NOT NULL,
            user_id STRING NOT NULL,
            title STRING NOT NULL,
            visibility STRING NOT NULL,
            created_at TIMESTAMP,
            updated_at TIMESTAMP
        ) USING DELTA
        """,
        """
        CREATE TABLE IF NOT EXISTS chat_messages (
            id STRING NOT NULL,
            chat_id STRING NOT NULL,
            role STRING NOT NULL,
            content STRING NOT NULL,
            parts STRING,
            source STRING,
            created_at TIMESTAMP
        ) USING DELTA
        """,
        """
        CREATE TABLE IF NOT EXISTS chat_votes (
            chat_id STRING NOT NULL,
            message_id STRING NOT NULL,
            is_upvoted BOOLEAN NOT NULL
        ) USING DELTA
        """,
        """
        CREATE TABLE IF NOT EXISTS qa_cache (
            id STRING NOT NULL,
            query_text STRING NOT NULL,
            query_embedding ARRAY<DOUBLE>,
            response_text STRING NOT NULL,
            response_parts STRING,
            source STRING NOT NULL,
            created_at TIMESTAMP,
            ttl_hours INT NOT NULL,
            hit_count BIGINT
        ) USING DELTA
        """,
    ]

    for sql in tables:
        execute_sql(w, warehouse_id, catalog, schema, sql.strip())

    # Enable Change Data Feed on qa_cache (required for Vector Search delta sync)
    print("\n  Enabling Change Data Feed on qa_cache...")
    execute_sql(
        w, warehouse_id, catalog, schema,
        "ALTER TABLE qa_cache SET TBLPROPERTIES (delta.enableChangeDataFeed = true)",
    )


def create_vector_search_index(
    w: WorkspaceClient, catalog: str, schema: str, vs_endpoint: str
) -> None:
    """Create Vector Search index on the qa_cache table."""
    index_name = f"{catalog}.{schema}.qa_cache_vs_index"
    source_table = f"{catalog}.{schema}.qa_cache"

    print(f"\n=== Creating Vector Search Index: {index_name} ===\n")
    print(f"  Source table: {source_table}")
    print(f"  Endpoint: {vs_endpoint}")

    # Check if index already exists
    try:
        existing = w.vector_search_indexes.get_index(index_name)
        print(f"  Index already exists (status: {existing.status}). Skipping.")
        return
    except Exception:
        pass

    try:
        w.vector_search_indexes.create_index(
            name=index_name,
            endpoint_name=vs_endpoint,
            primary_key="id",
            index_type="DELTA_SYNC",
            delta_sync_index_spec={
                "source_table": source_table,
                "embedding_vector_columns": [
                    {"name": "query_embedding", "embedding_dimension": 1024}
                ],
                "pipeline_type": "TRIGGERED",
            },
        )
        print("  Index creation initiated (may take a few minutes to become ready).")
    except Exception as e:
        # Fallback: show manual CLI command
        print(f"  WARNING: SDK creation failed: {e}")
        print(f"\n  To create manually, run:")
        print(f"  databricks api post /api/2.0/vector-search/indexes --json '{{")
        print(f'    "name": "{index_name}",')
        print(f'    "endpoint_name": "{vs_endpoint}",')
        print(f'    "primary_key": "id",')
        print(f'    "index_type": "DELTA_SYNC",')
        print(f'    "delta_sync_index_spec": {{')
        print(f'      "source_table": "{source_table}",')
        print(f'      "embedding_vector_columns": [{{"name": "query_embedding", "embedding_dimension": 1024}}],')
        print(f'      "pipeline_type": "TRIGGERED"')
        print(f"    }}}}'")


def main():
    args = parse_args()
    validate_args(args)

    print("Supervisor Chatbot — Table & Index Setup")
    print("=" * 50)

    w = get_client(args.profile)
    print(f"Connected to: {w.config.host}")
    print(f"Catalog:      {args.catalog}")
    print(f"Schema:       {args.schema}")
    print(f"Warehouse:    {args.warehouse_id}")

    create_tables(w, args.warehouse_id, args.catalog, args.schema)

    if not args.skip_vs_index:
        create_vector_search_index(w, args.catalog, args.schema, args.vs_endpoint)

    print("\n=== Setup Complete ===")
    print(f"\nTables created in: {args.catalog}.{args.schema}")
    print("  - chat_users")
    print("  - chat_sessions")
    print("  - chat_messages")
    print("  - chat_votes")
    print("  - qa_cache (with Change Data Feed enabled)")
    if not args.skip_vs_index:
        print(f"\nVector Search index: {args.catalog}.{args.schema}.qa_cache_vs_index")
        print(f"Vector Search endpoint: {args.vs_endpoint}")


if __name__ == "__main__":
    main()
