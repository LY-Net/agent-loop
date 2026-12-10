"""Agent Trace 管理查询 API。"""

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.admin_auth import require_admin_access
from app.db.session import get_db
from app.models.observability import (
    AgentEvent,
    AgentRun,
    AgentSpan,
    AgentTrace,
)
from app.schemas.admin import TraceListItem, TraceListResponse


router = APIRouter(
    prefix="/traces",
    tags=["Observability"],
    dependencies=[Depends(require_admin_access)],
)


def _trace_filters(
    *,
    status: str | None,
    user_id: str | None,
    session_id: str | None,
    query: str | None,
    started_from: datetime | None,
    started_to: datetime | None,
):
    filters = []

    if status:
        filters.append(AgentTrace.status == status)
    if user_id:
        filters.append(AgentTrace.user_id == user_id)
    if session_id:
        filters.append(AgentTrace.session_id == session_id)
    if query:
        filters.append(
            AgentTrace.input_data["message"].astext.ilike(
                f"%{query.strip()}%"
            )
        )
    if started_from:
        filters.append(AgentTrace.started_at >= started_from)
    if started_to:
        filters.append(AgentTrace.started_at <= started_to)

    return filters


def _extract_intent(output: dict | None) -> str | None:
    intent = (output or {}).get("intent")

    if not isinstance(intent, dict):
        return None

    return intent.get("final_intent") or (
        (intent.get("fine") or {}).get("primary_intent")
        if isinstance(intent.get("fine"), dict)
        else None
    )


@router.get("", response_model=TraceListResponse)
async def list_traces(
    status: str | None = None,
    user_id: str | None = None,
    session_id: str | None = None,
    query: str | None = None,
    started_from: datetime | None = None,
    started_to: datetime | None = None,
    limit: int = Query(default=20, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    session: AsyncSession = Depends(get_db),
):
    filters = _trace_filters(
        status=status,
        user_id=user_id,
        session_id=session_id,
        query=query,
        started_from=started_from,
        started_to=started_to,
    )
    total = await session.scalar(
        select(func.count())
        .select_from(AgentTrace)
        .where(*filters)
    )
    traces = list((await session.scalars(
        select(AgentTrace)
        .where(*filters)
        .order_by(AgentTrace.started_at.desc(), AgentTrace.trace_id)
        .offset(offset)
        .limit(limit)
    )).all())

    return TraceListResponse(
        items=[
            TraceListItem(
                trace_id=item.trace_id,
                request_id=item.request_id,
                user_id=item.user_id,
                session_id=item.session_id,
                status=item.status,
                message=str((item.input_data or {}).get("message") or ""),
                intent=_extract_intent(item.output_data),
                execution_status=(item.output_data or {}).get(
                    "execution_status"
                ),
                duration_ms=item.duration_ms,
                error_message=item.error_message,
                started_at=item.started_at,
                ended_at=item.ended_at,
            )
            for item in traces
        ],
        total=int(total or 0),
        limit=limit,
        offset=offset,
    )


@router.get("/{trace_id}")
async def get_trace(
    trace_id: str,
    session: AsyncSession = Depends(get_db),
):
    trace = await session.get(AgentTrace, trace_id)

    if trace is None:
        raise HTTPException(status_code=404, detail="Trace not found")

    runs = list((await session.scalars(
        select(AgentRun).where(AgentRun.trace_id == trace_id)
    )).all())
    spans = list((await session.scalars(
        select(AgentSpan)
        .where(AgentSpan.trace_id == trace_id)
        .order_by(AgentSpan.started_at)
    )).all())
    events = list((await session.scalars(
        select(AgentEvent)
        .where(AgentEvent.trace_id == trace_id)
        .order_by(AgentEvent.created_at)
    )).all())

    return {
        "trace": {
            "trace_id": trace.trace_id,
            "request_id": trace.request_id,
            "user_id": trace.user_id,
            "session_id": trace.session_id,
            "status": trace.status,
            "input": trace.input_data,
            "output": trace.output_data,
            "error": trace.error_message,
            "duration_ms": trace.duration_ms,
            "started_at": trace.started_at,
            "ended_at": trace.ended_at,
        },
        "runs": [
            {
                "run_id": item.run_id,
                "agent_name": item.agent_name,
                "status": item.status,
                "duration_ms": item.duration_ms,
            }
            for item in runs
        ],
        "spans": [
            {
                "span_id": item.span_id,
                "parent_span_id": item.parent_span_id,
                "span_name": item.span_name,
                "span_type": item.span_type,
                "status": item.status,
                "input": item.input_data,
                "output": item.output_data,
                "error": item.error_message,
                "duration_ms": item.duration_ms,
                "started_at": item.started_at,
                "ended_at": item.ended_at,
            }
            for item in spans
        ],
        "events": [
            {
                "event_id": item.event_id,
                "span_id": item.span_id,
                "event_type": item.event_type,
                "event_data": item.event_data,
                "created_at": item.created_at,
            }
            for item in events
        ],
    }
