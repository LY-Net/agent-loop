"""管理后台查询响应结构。"""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class TraceListItem(BaseModel):
    trace_id: str
    request_id: str
    user_id: str
    session_id: str
    status: str
    message: str
    intent: str | None = None
    execution_status: str | None = None
    duration_ms: int | None = None
    error_message: str | None = None
    started_at: datetime
    ended_at: datetime | None = None


class TraceListResponse(BaseModel):
    items: list[TraceListItem] = Field(default_factory=list)
    total: int
    limit: int
    offset: int


class AdminToolListItem(BaseModel):
    tool_id: str
    server_id: str | None
    provider_type: str
    name: str
    description: str
    capabilities: list[str]
    keywords: list[str]
    status: str
    schema_version: str | None
    updated_at: datetime


class AdminToolListResponse(BaseModel):
    items: list[AdminToolListItem] = Field(default_factory=list)
    total: int
    limit: int
    offset: int


class AdminRagDocumentItem(BaseModel):
    document_id: str
    title: str
    source: str
    status: str
    chunk_count: int
    metadata: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class AdminRagDocumentListResponse(BaseModel):
    items: list[AdminRagDocumentItem] = Field(default_factory=list)
    total: int
    limit: int
    offset: int


class AdminAgentChatRequest(BaseModel):
    """单一超级管理员从控制台发起的 Agent 对话。"""

    session_id: str | None = Field(default=None, max_length=128)
    message: str = Field(min_length=1, max_length=10_000)
    metadata: dict[str, Any] = Field(default_factory=dict)
