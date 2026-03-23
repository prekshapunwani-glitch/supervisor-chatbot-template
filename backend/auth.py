"""Databricks authentication utilities.

Supports two modes:
- Production (Databricks App): OAuth via auto-injected DATABRICKS_CLIENT_ID/SECRET
- Local dev: Databricks CLI profile authentication
"""

import logging
import os

from databricks.sdk import WorkspaceClient
from fastapi import Request

from backend.config import DATABRICKS_CONFIG_PROFILE

logger = logging.getLogger(__name__)

_workspace_client: WorkspaceClient | None = None


def get_workspace_client() -> WorkspaceClient:
    """Get or create a WorkspaceClient with appropriate auth."""
    global _workspace_client
    if _workspace_client is not None:
        return _workspace_client

    # Production: env vars auto-injected by Databricks Apps
    if os.getenv("DATABRICKS_CLIENT_ID"):
        logger.info("Using OAuth (service principal) authentication")
        _workspace_client = WorkspaceClient()
    elif DATABRICKS_CONFIG_PROFILE:
        logger.info("Using CLI profile: %s", DATABRICKS_CONFIG_PROFILE)
        _workspace_client = WorkspaceClient(profile=DATABRICKS_CONFIG_PROFILE)
    else:
        logger.info("Using auto-detected authentication")
        _workspace_client = WorkspaceClient()

    return _workspace_client


def get_databricks_host() -> str:
    """Get the workspace hostname (with https://)."""
    w = get_workspace_client()
    host = w.config.host
    if not host.startswith("https://"):
        host = f"https://{host}"
    return host.rstrip("/")


def get_databricks_token() -> str:
    """Get a fresh authentication token.

    The SDK handles token refresh automatically via the authenticate() callable.
    """
    w = get_workspace_client()
    header_factory = w.config.authenticate
    headers = header_factory()
    auth_header = headers.get("Authorization", "")
    if auth_header.startswith("Bearer "):
        return auth_header[7:]
    return auth_header


def get_headers() -> dict[str, str]:
    """Get auth headers for Databricks API calls."""
    return {"Authorization": f"Bearer {get_databricks_token()}"}


def get_user_from_request(request: Request) -> dict:
    """Extract user identity from reverse-proxy headers or fallback."""
    user_id = request.headers.get("X-Forwarded-User", "")
    email = request.headers.get("X-Forwarded-Email", "")
    name = request.headers.get("X-Forwarded-Preferred-Username", "")

    # Local dev fallback
    if not user_id:
        user_id = os.getenv("DEV_USER_ID", "local-dev-user")
        email = os.getenv("DEV_USER_EMAIL", "dev@localhost")
        name = "Local Developer"

    return {"id": user_id, "email": email, "name": name}
