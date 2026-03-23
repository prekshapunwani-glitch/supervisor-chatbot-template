"""Pydantic models for chat data structures."""

from datetime import datetime

from pydantic import BaseModel, Field


class Session(BaseModel):
    id: str
    user_id: str
    title: str = "New Chat"
    visibility: str = "private"
    created_at: datetime | None = None
    updated_at: datetime | None = None


class Message(BaseModel):
    id: str
    chat_id: str
    role: str  # 'user' | 'assistant'
    content: str
    parts: str | None = None  # JSON string of full message parts
    source: str | None = None  # 'cache' | 'genie' | 'rag' | 'supervisor'
    created_at: datetime | None = None


class Vote(BaseModel):
    chat_id: str
    message_id: str
    is_upvoted: bool


class ChatRequest(BaseModel):
    session_id: str | None = None
    message: str
    title: str | None = None


class VoteRequest(BaseModel):
    chat_id: str
    message_id: str
    is_upvoted: bool


class SessionUpdate(BaseModel):
    title: str | None = None
    visibility: str | None = None
