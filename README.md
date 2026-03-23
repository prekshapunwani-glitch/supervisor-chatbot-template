# AI Supervisor Chatbot — Databricks App Template

A production-ready chatbot application that serves as the unified UI for a **Multi-Agent Supervisor**, with built-in **semantic caching** and **conversation history**. Deployed as a Databricks App.

## Problem Statement

Enterprise teams need a single conversational interface to query diverse data sources — structured data in warehouses (via Genie) and unstructured documents (via RAG). Key challenges:

1. **Fragmented access** — Different teams use different tools; there's no single pane of glass
2. **Redundant LLM costs** — Similar questions from multiple users trigger separate, expensive LLM calls
3. **No conversation persistence** — Insights from previous sessions are lost

## Solution

This template provides a full-stack chatbot that:

- **Routes queries** to specialized sub-agents (Genie Spaces + RAG) via a Multi-Agent Supervisor (MAS)
- **Caches responses** using embedding similarity to avoid redundant LLM calls (saves tokens and latency)
- **Persists conversations** in Delta tables so users can resume previous chats
- **Shows source attribution** — badges on each response indicating Cache, Genie, RAG, or Supervisor origin

## Architecture

```
┌─────────────────────────────────────────────────────────┐
│                   Frontend (React + Vite)                │
│  ┌──────────────┐  ┌─────────────────────────────────┐  │
│  │  Chat History │  │         Active Chat Pane        │  │
│  │  (Left Panel) │  │  - Streaming responses           │  │
│  │  - Sessions   │  │  - Source badges                 │  │
│  │  - Search     │  │    (Cache | Genie | RAG)        │  │
│  └──────────────┘  └─────────────────────────────────┘  │
└─────────────────────┬───────────────────────────────────┘
                      │ REST + SSE
                      ▼
┌─────────────────────────────────────────────────────────┐
│              Backend (FastAPI / Python)                   │
│                                                          │
│  ┌────────────────────────────────────────────────────┐  │
│  │              Semantic Cache Layer                   │  │
│  │  - Embed query (BGE-large, 1024 dim)               │  │
│  │  - Vector Search for similar past Q&A              │  │
│  │  - TTL-based expiration                            │  │
│  │  - Cache HIT → return instantly, skip LLM          │  │
│  └──────────────────┬─────────────────────────────────┘  │
│                     │ Cache Miss                          │
│                     ▼                                     │
│  ┌────────────────────────────────────────────────────┐  │
│  │         Multi-Agent Supervisor (MAS)               │  │
│  │  - Routes to Genie Spaces (structured data)        │  │
│  │  - Routes to RAG Agent (documents)                 │  │
│  │  - Synthesizes and streams response                │  │
│  └────────────────────────────────────────────────────┘  │
│                                                          │
│  ┌────────────────────────────────────────────────────┐  │
│  │         Conversation History (Delta Tables)        │  │
│  │  - chat_sessions, chat_messages, chat_votes        │  │
│  │  - SQL Statement Execution API                     │  │
│  └────────────────────────────────────────────────────┘  │
└─────────────────────────────────────────────────────────┘
```

## Prerequisites

Before deploying, you need:

1. **A Databricks workspace** with:
   - A **SQL Warehouse** (serverless recommended)
   - A **Unity Catalog** catalog and schema for storing tables
   - A **Vector Search endpoint** (create one via the UI if needed)

2. **A Multi-Agent Supervisor endpoint** — created via [Agent Bricks](https://docs.databricks.com/aws/en/generative-ai/agent-bricks/multi-agent-supervisor) or the `agent-openai-agents-sdk-multiagent` template. This should route to:
   - One or more **Genie Spaces** for structured data queries
   - A **RAG/Knowledge Assistant** endpoint for document queries

3. **Databricks CLI** installed and authenticated:
   ```bash
   databricks auth login --profile my-workspace
   ```

4. **Python 3.11+** and **Node.js 20+** for local development

## Quick Start

### 1. Clone and configure

```bash
# Copy this template
cp -r supervisor-chatbot/ my-chatbot/
cd my-chatbot

# Copy the environment template
cp .env.example .env
```

Edit `.env` with your workspace details:

```bash
DATABRICKS_CONFIG_PROFILE=my-workspace-profile
DATABRICKS_SERVING_ENDPOINT=my-mas-endpoint
SQL_WAREHOUSE_ID=abc123def456
CATALOG=my_catalog
SCHEMA=my_schema
EMBEDDING_ENDPOINT=databricks-bge-large-en
VS_INDEX_NAME=my_catalog.my_schema.qa_cache_vs_index
VS_ENDPOINT_NAME=my-vs-endpoint
```

### 2. Create tables and Vector Search index

```bash
pip install databricks-sdk

python scripts/setup_tables.py \
  --profile my-workspace-profile \
  --catalog my_catalog \
  --schema my_schema \
  --warehouse-id abc123def456 \
  --vs-endpoint my-vs-endpoint
```

This creates 5 Delta tables (`chat_users`, `chat_sessions`, `chat_messages`, `chat_votes`, `qa_cache`) and a Vector Search index (`qa_cache_vs_index`).

### 3. Update deployment config

Edit `databricks.yml` — replace the `default` values in the `variables` section:

| Variable | Description | Example |
|---|---|---|
| `serving_endpoint_name` | Your MAS endpoint name | `my-supervisor-endpoint` |
| `rag_agent_endpoint_name` | Your RAG endpoint name | `my-rag-agent` |
| `sql_warehouse_id` | Your SQL warehouse ID | `abc123def456` |
| `catalog_name` | Your UC catalog | `my_catalog` |
| `schema_name` | Your UC schema | `my_schema` |
| `vs_endpoint_name` | Your VS endpoint | `my-vs-endpoint` |
| `resource_name_suffix` | App name suffix | `dev-yourname` |

Edit `app.yaml` — update the `value` fields for each environment variable.

### 4. Build and deploy

```bash
# Build the React frontend
cd frontend && npm install && npm run build && cd ..

# Validate and deploy
databricks bundle validate -t dev
databricks bundle deploy -t dev

# Start the app
databricks bundle run supervisor_chatbot -t dev
```

### 5. Grant permissions to the app service principal

After the first deployment, the app's service principal needs access to your Delta tables and SQL warehouse. Find the service principal client ID:

```bash
databricks api get /api/2.0/apps/YOUR_APP_NAME | jq .service_principal_client_id
```

Then grant permissions (replace `<sp-client-id>` with the value above):

```sql
-- Run these in a SQL editor or via the Statement Execution API
GRANT USE CATALOG ON CATALOG your_catalog TO `<sp-client-id>`;
GRANT USE SCHEMA ON SCHEMA your_catalog.your_schema TO `<sp-client-id>`;
GRANT ALL PRIVILEGES ON SCHEMA your_catalog.your_schema TO `<sp-client-id>`;
```

### 6. Access the app

After deployment, the app URL is shown in the output. Open it in your browser.

## Local Development

```bash
# Terminal 1: Start the backend
pip install -r requirements.txt
source .env  # or export vars manually
python -m uvicorn backend.main:app --reload --port 8000

# Terminal 2: Start the frontend (hot reload)
cd frontend && npm install && npm run dev
```

Open http://localhost:5173 (Vite proxies API calls to the backend on port 8000).

## Configuration Reference

### Environment Variables

| Variable | Required | Default | Description |
|---|---|---|---|
| `DATABRICKS_SERVING_ENDPOINT` | Yes | — | MAS supervisor endpoint name |
| `SQL_WAREHOUSE_ID` | Yes | — | SQL warehouse for Delta table queries |
| `CATALOG` | Yes | — | Unity Catalog catalog name |
| `SCHEMA` | Yes | — | Unity Catalog schema name |
| `EMBEDDING_ENDPOINT` | No | `databricks-bge-large-en` | Foundation Model for embeddings |
| `VS_INDEX_NAME` | Yes | — | Full name of the Vector Search index |
| `VS_ENDPOINT_NAME` | Yes | — | Vector Search endpoint name |
| `CACHE_SIMILARITY_THRESHOLD` | No | `0.95` | Cosine similarity threshold for cache hits |
| `CACHE_TTL_GENIE_HOURS` | No | `24` | Cache TTL for Genie (data) responses |
| `CACHE_TTL_RAG_HOURS` | No | `168` | Cache TTL for RAG (document) responses |
| `CACHE_TTL_SUPERVISOR_HOURS` | No | `72` | Cache TTL for other responses |

### Cache Tuning

- **Similarity threshold (0.95)**: Higher = fewer false positives, more cache misses. Lower = more hits but risk of returning incorrect cached answers. We recommend 0.92-0.98.
- **TTL (hours)**: Genie answers depend on live data (24h default). RAG answers depend on documents that change less frequently (7 days default). Adjust based on your data freshness requirements.

## Project Structure

```
supervisor-chatbot/
├── app.yaml                    # Databricks App runtime config
├── databricks.yml              # DAB bundle config (parameterized)
├── requirements.txt            # Python dependencies
├── .env.example                # Local dev environment template
│
├── backend/
│   ├── main.py                 # FastAPI entry point + API routes
│   ├── config.py               # All configuration (from env vars)
│   ├── auth.py                 # Databricks auth (OAuth + CLI)
│   ├── db/
│   │   ├── sql_client.py       # Statement Execution API wrapper
│   │   ├── chat_store.py       # Chat history CRUD (Delta tables)
│   │   └── models.py           # Pydantic data models
│   ├── cache/
│   │   ├── semantic_cache.py   # Cache lookup + write-back
│   │   └── embeddings.py       # Foundation Model embedding
│   └── agents/
│       └── supervisor.py       # MAS endpoint streaming
│
├── frontend/
│   ├── src/
│   │   ├── components/         # React UI components
│   │   ├── hooks/              # useChat, useChatHistory
│   │   ├── api/client.ts       # API client with SSE streaming
│   │   └── types/index.ts      # TypeScript types
│   └── ...
│
└── scripts/
    └── setup_tables.py         # One-time table + index setup
```

## Customization Guide

### Adding new sub-agents

1. Create the agent endpoint in your workspace
2. Add it to your MAS supervisor via Agent Bricks UI
3. Update `detect_source()` in `backend/agents/supervisor.py` to recognize the new agent's response patterns
4. Add a new badge color in `frontend/src/components/SourceBadge.tsx`

### Changing the data schema

1. Modify table DDL in `scripts/setup_tables.py`
2. Modify Pydantic models in `backend/db/models.py`
3. Modify CRUD queries in `backend/db/chat_store.py`

### Disabling semantic cache

Set `CACHE_SIMILARITY_THRESHOLD=1.1` (above max cosine similarity) — the cache will never hit. Or remove the cache lookup call in `backend/main.py`.

### Using a different embedding model

Change `EMBEDDING_ENDPOINT` to any Foundation Model API endpoint that returns embeddings. Update the Vector Search index dimension if the model uses a different embedding size.

## Tech Stack

| Layer | Technology |
|---|---|
| Frontend | React 18, Vite, TypeScript, Tailwind CSS |
| Backend | FastAPI, Uvicorn, Python 3.11 |
| AI Routing | Databricks Multi-Agent Supervisor (Agent Bricks) |
| Data Queries | Genie Spaces (via MAS) |
| Document Q&A | RAG Agent (via MAS) |
| Semantic Cache | Delta table + Vector Search + BGE-large embeddings |
| Chat History | Delta tables via SQL Statement Execution API |
| Deployment | Databricks Apps + DAB (Databricks Asset Bundles) |

## API Reference

| Endpoint | Method | Description |
|---|---|---|
| `/health` | GET | Health check |
| `/api/config` | GET | Feature flags |
| `/api/sessions` | GET | List user's chat sessions |
| `/api/sessions/{id}` | GET | Get session with messages |
| `/api/sessions/{id}` | DELETE | Delete a session |
| `/api/sessions/{id}` | PATCH | Update session title/visibility |
| `/api/chat` | POST | Send message (returns SSE stream or JSON for cache hits) |
| `/api/vote` | POST | Submit feedback (thumbs up/down) |
