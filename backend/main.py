"""FastAPI application — PharmaCo AI Supervisor Chatbot.

Provides REST API for chat, session management, and feedback.
Serves the React frontend as static files in production.
"""

import asyncio
import json
import logging
import os
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from backend.agents import supervisor
from backend.auth import get_user_from_request
from backend.cache import semantic_cache
from backend.db import chat_store
from backend.db.models import ChatRequest, SessionUpdate, VoteRequest

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(title="PharmaCo AI Supervisor Chatbot")

# CORS for local development (Vite dev server on port 5173)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------------------------------------------------------------------------
# Health
# ---------------------------------------------------------------------------

@app.get("/health")
async def health():
    return {"status": "ok", "app": "pharma-supervisor-chatbot"}


@app.get("/api/config")
async def get_config():
    return {
        "features": {
            "chatHistory": True,
            "semanticCache": True,
            "feedback": True,
        }
    }


# ---------------------------------------------------------------------------
# Sessions
# ---------------------------------------------------------------------------

@app.get("/api/sessions")
async def list_sessions(request: Request, limit: int = 50):
    user = get_user_from_request(request)
    sessions = await chat_store.get_sessions(user["id"], limit=limit)
    return {"sessions": [s.model_dump() for s in sessions]}


@app.get("/api/sessions/{session_id}")
async def get_session(session_id: str, request: Request):
    user = get_user_from_request(request)
    session = await chat_store.get_session(session_id)
    if not session or session.user_id != user["id"]:
        return JSONResponse(status_code=404, content={"error": "Session not found"})

    messages = await chat_store.get_messages(session_id)
    votes = await chat_store.get_votes(session_id)

    return {
        "session": session.model_dump(),
        "messages": [m.model_dump() for m in messages],
        "votes": [v.model_dump() for v in votes],
    }


@app.delete("/api/sessions/{session_id}")
async def delete_session(session_id: str, request: Request):
    user = get_user_from_request(request)
    session = await chat_store.get_session(session_id)
    if not session or session.user_id != user["id"]:
        return JSONResponse(status_code=404, content={"error": "Session not found"})

    await chat_store.delete_session(session_id)
    return {"status": "deleted"}


@app.patch("/api/sessions/{session_id}")
async def update_session(session_id: str, body: SessionUpdate, request: Request):
    user = get_user_from_request(request)
    session = await chat_store.get_session(session_id)
    if not session or session.user_id != user["id"]:
        return JSONResponse(status_code=404, content={"error": "Session not found"})

    if body.title is not None:
        await chat_store.update_session_title(session_id, body.title)
    if body.visibility is not None:
        await chat_store.update_session_visibility(session_id, body.visibility)

    return {"status": "updated"}


# ---------------------------------------------------------------------------
# Chat
# ---------------------------------------------------------------------------

@app.post("/api/chat")
async def chat(body: ChatRequest, request: Request):
    """Send a message and get a streaming response.

    Flow:
    1. Create or retrieve session
    2. Save user message
    3. Check semantic cache
    4. If cache miss, query MAS supervisor (streaming)
    5. Save assistant message + write to cache
    """
    try:
        user = get_user_from_request(request)
        logger.info("Chat request from user=%s, message=%s", user["id"], body.message[:50])
    except Exception as e:
        logger.error("Failed to get user: %s", e, exc_info=True)
        return JSONResponse(status_code=500, content={"error": f"Auth error: {str(e)}"})

    try:
        # Ensure user exists
        await chat_store.ensure_user(user["id"], user["email"])

        # Create or get session
        session_id = body.session_id
        if not session_id:
            title = body.title or body.message[:50] + ("..." if len(body.message) > 50 else "")
            session_id = await chat_store.create_session(user["id"], title)

        # Save user message
        await chat_store.save_message(
            chat_id=session_id,
            role="user",
            content=body.message,
        )

        # Check semantic cache
        cache_hit = await semantic_cache.lookup(body.message)
        if cache_hit:
            # Save cached assistant message
            await chat_store.save_message(
                chat_id=session_id,
                role="assistant",
                content=cache_hit.response_text,
                source="cache",
            )
            return JSONResponse(content={
                "session_id": session_id,
                "message": cache_hit.response_text,
                "source": "cache",
                "cached": True,
            })

        # Cache miss — stream from supervisor
        async def event_stream():
            full_response = []
            try:
                async for chunk in supervisor.query_streaming(
                    history=await _get_history_dicts(session_id),
                    user_message=body.message,
                ):
                    full_response.append(chunk)
                    yield f"data: {json.dumps({'chunk': chunk, 'session_id': session_id})}\n\n"

                complete_text = "".join(full_response)
                source = supervisor.detect_source(complete_text)

                yield f"data: {json.dumps({'done': True, 'session_id': session_id, 'source': source})}\n\n"

                asyncio.create_task(_post_response_tasks(
                    session_id, body.message, complete_text, source
                ))

            except Exception as e:
                logger.error("Streaming error: %s", e, exc_info=True)
                yield f"data: {json.dumps({'error': str(e)})}\n\n"

        return StreamingResponse(
            event_stream(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Session-Id": session_id,
            },
        )
    except Exception as e:
        logger.error("Chat endpoint error: %s", e, exc_info=True)
        return JSONResponse(
            status_code=500,
            content={"error": str(e), "detail": type(e).__name__},
        )


async def _post_response_tasks(
    session_id: str, query_text: str, response_text: str, source: str
):
    """Save assistant message and write to cache after streaming completes."""
    try:
        await chat_store.save_message(
            chat_id=session_id,
            role="assistant",
            content=response_text,
            source=source,
        )
    except Exception:
        logger.warning("Failed to save assistant message", exc_info=True)

    try:
        await semantic_cache.write(
            query_text=query_text,
            response_text=response_text,
            response_parts=None,
            source=source,
        )
    except Exception:
        logger.warning("Failed to write to semantic cache", exc_info=True)


async def _get_history_dicts(session_id: str) -> list[dict]:
    """Get message history as simple dicts for the supervisor."""
    messages = await chat_store.get_messages(session_id)
    # Exclude the most recent user message (it's passed separately)
    history = messages[:-1] if messages else []
    return [{"role": m.role, "content": m.content} for m in history]


# ---------------------------------------------------------------------------
# Feedback
# ---------------------------------------------------------------------------

@app.post("/api/vote")
async def vote(body: VoteRequest, request: Request):
    await chat_store.vote_message(body.chat_id, body.message_id, body.is_upvoted)
    return {"status": "voted"}


# ---------------------------------------------------------------------------
# Static files (React frontend) — must be last
# ---------------------------------------------------------------------------

frontend_dist = Path(__file__).parent.parent / "frontend" / "dist"
if frontend_dist.exists():
    app.mount("/", StaticFiles(directory=str(frontend_dist), html=True), name="frontend")
