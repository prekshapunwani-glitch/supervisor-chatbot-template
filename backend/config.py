"""Application configuration loaded from environment variables.

All settings are configurable via environment variables, making this template
easy to adapt for different workspaces, catalogs, and serving endpoints.

Required env vars (set in app.yaml or .env):
    DATABRICKS_SERVING_ENDPOINT  - MAS supervisor endpoint name
    SQL_WAREHOUSE_ID             - SQL warehouse for Delta table queries
    CATALOG                      - Unity Catalog catalog name
    SCHEMA                       - Unity Catalog schema name

Optional env vars:
    EMBEDDING_ENDPOINT           - Foundation Model for embeddings (default: databricks-bge-large-en)
    VS_INDEX_NAME                - Vector Search index full name
    VS_ENDPOINT_NAME             - Vector Search endpoint name
    CACHE_SIMILARITY_THRESHOLD   - Cosine similarity threshold for cache hits (default: 0.95)
    CACHE_TTL_GENIE_HOURS        - Cache TTL for Genie responses (default: 24)
    CACHE_TTL_RAG_HOURS          - Cache TTL for RAG responses (default: 168)
    CACHE_TTL_SUPERVISOR_HOURS   - Cache TTL for supervisor responses (default: 72)
"""

import os


# ---------------------------------------------------------------------------
# Databricks workspace (auto-detected in production, profile-based locally)
# ---------------------------------------------------------------------------
DATABRICKS_HOST = os.getenv("DATABRICKS_HOST", "")
DATABRICKS_CONFIG_PROFILE = os.getenv("DATABRICKS_CONFIG_PROFILE", "")

# ---------------------------------------------------------------------------
# SQL Warehouse for Delta table queries
# ---------------------------------------------------------------------------
SQL_WAREHOUSE_ID = os.getenv("SQL_WAREHOUSE_ID", "")

# ---------------------------------------------------------------------------
# Unity Catalog location for chat history + cache tables
# ---------------------------------------------------------------------------
CATALOG = os.getenv("CATALOG", "")
SCHEMA = os.getenv("SCHEMA", "")

# ---------------------------------------------------------------------------
# Serving endpoints
# ---------------------------------------------------------------------------
MAS_ENDPOINT = os.getenv("DATABRICKS_SERVING_ENDPOINT", "")
EMBEDDING_ENDPOINT = os.getenv("EMBEDDING_ENDPOINT", "databricks-bge-large-en")

# ---------------------------------------------------------------------------
# Vector Search (for semantic cache)
# ---------------------------------------------------------------------------
VS_INDEX_NAME = os.getenv("VS_INDEX_NAME", "")
VS_ENDPOINT_NAME = os.getenv("VS_ENDPOINT_NAME", "")

# ---------------------------------------------------------------------------
# Cache tuning parameters
# ---------------------------------------------------------------------------
CACHE_SIMILARITY_THRESHOLD = float(
    os.getenv("CACHE_SIMILARITY_THRESHOLD", "0.95")
)
CACHE_TTL_GENIE_HOURS = int(os.getenv("CACHE_TTL_GENIE_HOURS", "24"))
CACHE_TTL_RAG_HOURS = int(os.getenv("CACHE_TTL_RAG_HOURS", "168"))
CACHE_TTL_SUPERVISOR_HOURS = int(os.getenv("CACHE_TTL_SUPERVISOR_HOURS", "72"))
