"""Conversation history CRUD operations using Delta tables.

All functions use the SQL Statement Execution API via sql_client.
"""

import json
import logging
import uuid
from datetime import datetime

from backend.db.models import Message, Session, Vote
from backend.db import sql_client

logger = logging.getLogger(__name__)


def _new_id() -> str:
    return str(uuid.uuid4())


# ---------------------------------------------------------------------------
# Sessions
# ---------------------------------------------------------------------------

async def create_session(user_id: str, title: str = "New Chat") -> str:
    """Create a new chat session. Returns session ID."""
    session_id = _new_id()
    await sql_client.execute(
        """
        INSERT INTO chat_sessions (id, user_id, title, visibility, created_at, updated_at)
        VALUES (:id, :user_id, :title, 'private', current_timestamp(), current_timestamp())
        """,
        {"id": session_id, "user_id": user_id, "title": title},
    )
    return session_id


async def get_sessions(user_id: str, limit: int = 50) -> list[Session]:
    """Get chat sessions for a user, most recent first."""
    rows = await sql_client.execute(
        """
        SELECT id, user_id, title, visibility, created_at, updated_at
        FROM chat_sessions
        WHERE user_id = :user_id
        ORDER BY created_at DESC
        LIMIT :limit
        """,
        {"user_id": user_id, "limit": limit},
    )
    return [Session(**row) for row in rows]


async def get_session(session_id: str) -> Session | None:
    """Get a single session by ID."""
    rows = await sql_client.execute(
        "SELECT * FROM chat_sessions WHERE id = :id",
        {"id": session_id},
    )
    if not rows:
        return None
    return Session(**rows[0])


async def delete_session(session_id: str) -> None:
    """Delete a session and all its messages/votes."""
    # Delete votes for messages in this session
    await sql_client.execute(
        "DELETE FROM chat_votes WHERE chat_id = :chat_id",
        {"chat_id": session_id},
    )
    # Delete messages
    await sql_client.execute(
        "DELETE FROM chat_messages WHERE chat_id = :chat_id",
        {"chat_id": session_id},
    )
    # Delete session
    await sql_client.execute(
        "DELETE FROM chat_sessions WHERE id = :id",
        {"id": session_id},
    )


async def update_session_title(session_id: str, title: str) -> None:
    """Update the title of a chat session."""
    await sql_client.execute(
        """
        UPDATE chat_sessions
        SET title = :title, updated_at = current_timestamp()
        WHERE id = :id
        """,
        {"id": session_id, "title": title},
    )


async def update_session_visibility(session_id: str, visibility: str) -> None:
    """Update the visibility of a chat session."""
    await sql_client.execute(
        """
        UPDATE chat_sessions
        SET visibility = :visibility, updated_at = current_timestamp()
        WHERE id = :id
        """,
        {"id": session_id, "visibility": visibility},
    )


# ---------------------------------------------------------------------------
# Messages
# ---------------------------------------------------------------------------

async def save_message(
    chat_id: str,
    role: str,
    content: str,
    parts: list | None = None,
    source: str | None = None,
) -> str:
    """Save a message to a chat session. Returns message ID."""
    message_id = _new_id()
    parts_json = json.dumps(parts) if parts else None
    await sql_client.execute(
        """
        INSERT INTO chat_messages (id, chat_id, role, content, parts, source, created_at)
        VALUES (:id, :chat_id, :role, :content, :parts, :source, current_timestamp())
        """,
        {
            "id": message_id,
            "chat_id": chat_id,
            "role": role,
            "content": content,
            "parts": parts_json,
            "source": source,
        },
    )
    return message_id


async def get_messages(chat_id: str) -> list[Message]:
    """Get all messages for a chat session, ordered by time."""
    rows = await sql_client.execute(
        """
        SELECT id, chat_id, role, content, parts, source, created_at
        FROM chat_messages
        WHERE chat_id = :chat_id
        ORDER BY created_at ASC
        """,
        {"chat_id": chat_id},
    )
    return [Message(**row) for row in rows]


# ---------------------------------------------------------------------------
# Votes
# ---------------------------------------------------------------------------

async def vote_message(chat_id: str, message_id: str, is_upvoted: bool) -> None:
    """Upsert a vote on a message."""
    await sql_client.execute(
        """
        MERGE INTO chat_votes AS target
        USING (SELECT :chat_id AS chat_id, :message_id AS message_id) AS source
        ON target.chat_id = source.chat_id AND target.message_id = source.message_id
        WHEN MATCHED THEN UPDATE SET is_upvoted = :is_upvoted
        WHEN NOT MATCHED THEN INSERT (chat_id, message_id, is_upvoted)
          VALUES (:chat_id, :message_id, :is_upvoted)
        """,
        {
            "chat_id": chat_id,
            "message_id": message_id,
            "is_upvoted": is_upvoted,
        },
    )


async def get_votes(chat_id: str) -> list[Vote]:
    """Get all votes for a chat session."""
    rows = await sql_client.execute(
        "SELECT chat_id, message_id, is_upvoted FROM chat_votes WHERE chat_id = :chat_id",
        {"chat_id": chat_id},
    )
    return [Vote(**row) for row in rows]


# ---------------------------------------------------------------------------
# Users
# ---------------------------------------------------------------------------

async def ensure_user(user_id: str, email: str) -> None:
    """Ensure a user record exists (upsert)."""
    await sql_client.execute(
        """
        MERGE INTO chat_users AS target
        USING (SELECT :id AS id) AS source
        ON target.id = source.id
        WHEN NOT MATCHED THEN INSERT (id, email, created_at)
          VALUES (:id, :email, current_timestamp())
        """,
        {"id": user_id, "email": email},
    )
