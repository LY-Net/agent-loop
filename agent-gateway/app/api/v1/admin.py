"""管理后台聚合、配置和资源列表 API。"""

from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.admin_auth import admin_auth_enabled, require_admin_access
from app.api.tool_servers import get_tool_catalog_service
from app.core.config import settings
from app.db.session import get_db
from app.models.evaluation import EvaluationRun
from app.models.observability import AgentSpan, AgentTrace
from app.models.rag import RagChunk, RagDocument
from app.models.tool_catalog import CatalogTool, ToolServer
from app.schemas.admin import (
    AdminAgentChatRequest,
    AdminRagDocumentItem,
    AdminRagDocumentListResponse,
    AdminToolListItem,
    AdminToolListResponse,
)
from app.schemas.agent import AgentChatRequest, AgentChatResponse
from app.services.agent_service import agent_service
from app.tools.catalog.service import ToolCatalogService


router = APIRouter(
    prefix="/admin",
    tags=["Admin Console"],
    dependencies=[Depends(require_admin_access)],
)


class ToolStatusUpdate(BaseModel):
    status: str


def _status_dict(rows) -> dict[str, int]:
    return {
        str(status): int(count)
        for status, count in rows
    }


def _total_tokens(outputs: list[dict | None]) -> int:
    total = 0

    for output in outputs:
        usage = (output or {}).get("usage")
        value = usage.get("total_tokens") if isinstance(usage, dict) else None

        if isinstance(value, int) and not isinstance(value, bool):
            total += value

    return total


@router.get("/session")
async def get_admin_session():
    return {
        "authenticated": True,
        "auth_enabled": admin_auth_enabled(),
        "role": "super_admin",
        "environment": settings.APP_ENV,
    }


@router.post("/agent/chat", response_model=AgentChatResponse)
async def chat_with_agent(
    payload: AdminAgentChatRequest,
    request: Request,
):
    """以固定超级管理员身份调用 Agent，避免前端伪造用户身份。"""

    metadata = {
        **payload.metadata,
        "source": "admin_console",
        "admin_role": "super_admin",
    }
    chat_request = AgentChatRequest(
        user_id="super-admin",
        session_id=payload.session_id,
        message=payload.message,
        metadata=metadata,
    )

    return await agent_service.chat(
        request=chat_request,
        request_id=request.state.request_id,
        trace_id=request.state.trace_id,
        embedding_space_service=(
            request.app.state.embedding_space_service
        ),
        embedding_space_registry=(
            request.app.state.embedding_space_registry
        ),
    )


@router.get("/dashboard")
async def get_dashboard(
    hours: int = Query(default=168, ge=1, le=24 * 90),
    session: AsyncSession = Depends(get_db),
):
    now = datetime.now(timezone.utc)
    started_from = now - timedelta(hours=hours)
    trace_filter = AgentTrace.started_at >= started_from

    trace_status_rows = (
        await session.execute(
            select(AgentTrace.status, func.count())
            .where(trace_filter)
            .group_by(AgentTrace.status)
        )
    ).all()
    trace_status = _status_dict(trace_status_rows)
    trace_total = sum(trace_status.values())
    successful = trace_status.get("success", 0)
    failed = trace_status.get("failed", 0)
    average_duration = await session.scalar(
        select(func.avg(AgentTrace.duration_ms)).where(
            trace_filter,
            AgentTrace.duration_ms.is_not(None),
        )
    )

    day_bucket = func.date_trunc("day", AgentTrace.started_at).label(
        "day"
    )
    trend_rows = (
        await session.execute(
            select(
                day_bucket,
                func.count().label("total"),
                func.count().filter(
                    AgentTrace.status == "success"
                ).label("successful"),
                func.count().filter(
                    AgentTrace.status == "failed"
                ).label("failed"),
            )
            .where(trace_filter)
            .group_by(day_bucket)
            .order_by(day_bucket)
        )
    ).all()

    span_outputs = list((await session.scalars(
        select(AgentSpan.output_data).where(
            AgentSpan.started_at >= started_from,
            AgentSpan.span_type == "llm",
            AgentSpan.status == "success",
        )
    )).all())
    server_status = _status_dict((await session.execute(
        select(ToolServer.status, func.count()).group_by(ToolServer.status)
    )).all())
    tool_status = _status_dict((await session.execute(
        select(CatalogTool.status, func.count()).group_by(CatalogTool.status)
    )).all())
    rag_documents = int(await session.scalar(
        select(func.count()).select_from(RagDocument)
    ) or 0)
    rag_chunks = int(await session.scalar(
        select(func.count()).select_from(RagChunk)
    ) or 0)

    evaluation_runs = list((await session.scalars(
        select(EvaluationRun)
        .where(EvaluationRun.status == "completed")
        .order_by(EvaluationRun.created_at.desc())
        .limit(50)
    )).all())
    pass_rates = [
        float(item.metrics["pass_rate"])
        for item in evaluation_runs
        if isinstance(item.metrics.get("pass_rate"), (int, float))
    ]
    recent_traces = list((await session.scalars(
        select(AgentTrace)
        .order_by(AgentTrace.started_at.desc())
        .limit(8)
    )).all())

    return {
        "period": {
            "hours": hours,
            "started_from": started_from,
            "ended_at": now,
        },
        "summary": {
            "trace_count": trace_total,
            "successful_traces": successful,
            "failed_traces": failed,
            "success_rate": (
                successful / trace_total
                if trace_total
                else 0.0
            ),
            "average_duration_ms": (
                float(average_duration)
                if average_duration is not None
                else None
            ),
            "total_tokens": _total_tokens(span_outputs),
            "tool_server_count": sum(server_status.values()),
            "active_tool_count": tool_status.get("active", 0),
            "rag_document_count": rag_documents,
            "rag_chunk_count": rag_chunks,
            "evaluation_run_count": len(evaluation_runs),
            "evaluation_pass_rate": (
                sum(pass_rates) / len(pass_rates)
                if pass_rates
                else None
            ),
        },
        "trace_status": trace_status,
        "server_status": server_status,
        "tool_status": tool_status,
        "trace_trend": [
            {
                "date": row.day.date().isoformat(),
                "total": int(row.total),
                "successful": int(row.successful),
                "failed": int(row.failed),
            }
            for row in trend_rows
        ],
        "recent_traces": [
            {
                "trace_id": item.trace_id,
                "status": item.status,
                "message": str(
                    (item.input_data or {}).get("message") or ""
                ),
                "duration_ms": item.duration_ms,
                "started_at": item.started_at,
            }
            for item in recent_traces
        ],
        "latest_evaluation_runs": [
            {
                "evaluation_run_id": item.evaluation_run_id,
                "name": item.name,
                "model_name": item.model_name,
                "prompt_version": item.prompt_version,
                "pass_rate": item.metrics.get("pass_rate"),
                "created_at": item.created_at,
            }
            for item in evaluation_runs[:5]
        ],
    }


@router.get("/system/config")
async def get_safe_system_config():
    return {
        "application": {
            "name": settings.APP_NAME,
            "environment": settings.APP_ENV,
            "debug": settings.APP_DEBUG,
            "host": settings.APP_HOST,
            "port": settings.APP_PORT,
            "admin_auth_enabled": admin_auth_enabled(),
        },
        "llm": {
            "model": settings.DEEPSEEK_MODEL,
            "base_url": settings.DEEPSEEK_BASE_URL,
            "timeout_seconds": settings.DEEPSEEK_TIMEOUT,
            "max_retries": settings.DEEPSEEK_MAX_RETRIES,
            "api_key_configured": bool(settings.DEEPSEEK_API_KEY),
        },
        "agent": {
            "execution_timeout_seconds": settings.AGENT_EXECUTION_TIMEOUT,
            "tool_discovery_timeout_seconds": settings.TOOL_DISCOVERY_TIMEOUT,
            "tool_execution_timeout_seconds": settings.TOOL_EXECUTION_TIMEOUT,
            "tool_max_retries": settings.TOOL_MAX_RETRIES,
            "tool_retry_backoff_seconds": settings.TOOL_RETRY_BACKOFF,
            "tool_result_max_bytes": settings.TOOL_RESULT_MAX_BYTES,
            "mcp_request_timeout_seconds": settings.MCP_REQUEST_TIMEOUT,
        },
        "rag": {
            "top_k": settings.AGENT_RAG_TOP_K,
            "max_content_chars": settings.AGENT_RAG_MAX_CONTENT_CHARS,
            "retrieval_timeout_seconds": settings.RAG_RETRIEVAL_TIMEOUT,
        },
        "embedding": {
            "provider": settings.EMBEDDING_PROVIDER,
            "base_url": settings.EMBEDDING_BASE_URL,
            "model": settings.EMBEDDING_MODEL_NAME,
            "dimension": settings.EMBEDDING_DIMENSION,
            "timeout_seconds": settings.EMBEDDING_TIMEOUT,
            "batch_size": settings.EMBEDDING_BATCH_SIZE,
        },
    }


@router.get("/tools", response_model=AdminToolListResponse)
async def list_admin_tools(
    query: str | None = None,
    status: str | None = None,
    provider_type: str | None = None,
    server_id: str | None = None,
    limit: int = Query(default=20, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    session: AsyncSession = Depends(get_db),
):
    filters = []

    if query:
        pattern = f"%{query.strip()}%"
        filters.append(or_(
            CatalogTool.name.ilike(pattern),
            CatalogTool.description.ilike(pattern),
        ))
    if status:
        filters.append(CatalogTool.status == status)
    if provider_type:
        filters.append(CatalogTool.provider_type == provider_type)
    if server_id:
        filters.append(CatalogTool.server_id == server_id)

    total = await session.scalar(
        select(func.count()).select_from(CatalogTool).where(*filters)
    )
    tools = list((await session.scalars(
        select(CatalogTool)
        .where(*filters)
        .order_by(CatalogTool.updated_at.desc(), CatalogTool.name)
        .offset(offset)
        .limit(limit)
    )).all())

    return AdminToolListResponse(
        items=[
            AdminToolListItem(
                tool_id=item.tool_id,
                server_id=item.server_id,
                provider_type=item.provider_type,
                name=item.name,
                description=item.description,
                capabilities=item.capabilities or [],
                keywords=item.keywords or [],
                status=item.status,
                schema_version=item.schema_version,
                updated_at=item.updated_at,
            )
            for item in tools
        ],
        total=int(total or 0),
        limit=limit,
        offset=offset,
    )


@router.patch("/tools/{tool_id}/status")
async def update_admin_tool_status(
    tool_id: str,
    payload: ToolStatusUpdate,
    service: ToolCatalogService = Depends(get_tool_catalog_service),
):
    updated = await service.update_tool_status(tool_id, payload.status)
    return {"success": bool(updated)}


@router.get(
    "/rag/documents",
    response_model=AdminRagDocumentListResponse,
)
async def list_rag_documents(
    query: str | None = None,
    status: str | None = None,
    limit: int = Query(default=20, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    session: AsyncSession = Depends(get_db),
):
    filters = []

    if query:
        pattern = f"%{query.strip()}%"
        filters.append(or_(
            RagDocument.document_id.ilike(pattern),
            RagDocument.title.ilike(pattern),
            RagDocument.source.ilike(pattern),
        ))
    if status:
        filters.append(RagDocument.status == status)

    total = await session.scalar(
        select(func.count()).select_from(RagDocument).where(*filters)
    )
    rows = (await session.execute(
        select(RagDocument, func.count(RagChunk.id).label("chunk_count"))
        .outerjoin(RagChunk, RagChunk.document_id == RagDocument.id)
        .where(*filters)
        .group_by(RagDocument.id)
        .order_by(RagDocument.updated_at.desc())
        .offset(offset)
        .limit(limit)
    )).all()

    return AdminRagDocumentListResponse(
        items=[
            AdminRagDocumentItem(
                document_id=document.document_id,
                title=document.title,
                source=document.source,
                status=document.status,
                chunk_count=int(chunk_count),
                metadata=document.metadata_json,
                created_at=document.created_at,
                updated_at=document.updated_at,
            )
            for document, chunk_count in rows
        ],
        total=int(total or 0),
        limit=limit,
        offset=offset,
    )
