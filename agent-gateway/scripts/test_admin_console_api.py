"""管理后台鉴权、聚合与分页 API 集成测试。"""

import asyncio
import uuid

from datetime import datetime, timezone

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete

from app.api.v1.admin import router as admin_router
from app.api.v1.traces import router as trace_router
from app.core.config import settings
from app.db.session import AsyncSessionLocal, get_db
from app.middleware.trace import TraceMiddleware
from app.models.evaluation import EvaluationDataset, EvaluationRun
from app.models.observability import AgentRun, AgentSpan, AgentTrace
from app.models.rag import RagDocument
from app.models.tool_catalog import CatalogTool, ToolServer
from app.schemas.agent import AgentChatResponse
from app.services.agent_service import agent_service


async def create_fixtures(suffix: str) -> dict[str, str]:
    ids = {
        "trace_id": str(uuid.uuid4()),
        "run_id": str(uuid.uuid4()),
        "dataset_id": str(uuid.uuid4()),
        "evaluation_run_id": str(uuid.uuid4()),
        "server_id": str(uuid.uuid4()),
        "tool_id": str(uuid.uuid4()),
        "rag_id": str(uuid.uuid4()),
    }
    now = datetime.now(timezone.utc)

    async with AsyncSessionLocal() as session:
        session.add(AgentTrace(
            trace_id=ids["trace_id"],
            request_id=str(uuid.uuid4()),
            user_id=f"admin-user-{suffix}",
            session_id=f"admin-session-{suffix}",
            status="success",
            input_data={"message": f"admin-console-success-{suffix}"},
            output_data={
                "intent": {"final_intent": "admin_console_test"},
                "execution_status": "completed",
            },
            started_at=now,
            ended_at=now,
            duration_ms=120,
        ))
        await session.flush()
        session.add(AgentRun(
            run_id=ids["run_id"],
            trace_id=ids["trace_id"],
            agent_name="admin-console-test",
            status="success",
            input_data={},
            output_data={},
            started_at=now,
            ended_at=now,
            duration_ms=120,
        ))
        await session.flush()
        session.add(AgentSpan(
            trace_id=ids["trace_id"],
            run_id=ids["run_id"],
            span_name="llm_generation",
            span_type="llm",
            status="success",
            input_data={},
            output_data={"usage": {"total_tokens": 42}},
            started_at=now,
            ended_at=now,
            duration_ms=20,
        ))

        session.add(EvaluationDataset(
            dataset_id=ids["dataset_id"],
            name=f"admin-dataset-{suffix}",
            version="1.0.0",
            description="admin test",
        ))
        await session.flush()
        session.add(EvaluationRun(
            evaluation_run_id=ids["evaluation_run_id"],
            dataset_id=ids["dataset_id"],
            name=f"admin-eval-{suffix}",
            status="completed",
            metrics={"pass_rate": 0.75},
            total_cases=4,
            completed_cases=4,
            passed_cases=3,
            started_at=now,
            ended_at=now,
            duration_ms=30,
        ))

        session.add(ToolServer(
            server_id=ids["server_id"],
            name=f"admin-server-{suffix}",
            provider_type="mcp",
            server_url="https://example.invalid/mcp",
            description="admin test",
            status="connected",
            connection_config={},
        ))
        await session.flush()
        session.add(CatalogTool(
            tool_id=ids["tool_id"],
            server_id=ids["server_id"],
            provider_type="mcp",
            name=f"admin_tool_{suffix}",
            description="admin console tool",
            capabilities=["admin_test"],
            keywords=["admin"],
            input_schema={},
            tool_metadata={},
            status="active",
            source_key=f"mcp:{ids['server_id']}:admin_tool_{suffix}",
        ))
        session.add(RagDocument(
            id=ids["rag_id"],
            document_id=f"admin-rag-{suffix}",
            title=f"Admin RAG {suffix}",
            source="admin-console-test",
            content_hash=uuid.uuid4().hex,
            status="active",
            metadata_json={"test": True},
        ))
        await session.commit()

    return ids


async def cleanup(ids: dict[str, str]):
    async with AsyncSessionLocal() as session:
        await session.execute(
            delete(CatalogTool).where(CatalogTool.tool_id == ids["tool_id"])
        )
        await session.execute(
            delete(ToolServer).where(
                ToolServer.server_id == ids["server_id"]
            )
        )
        await session.execute(
            delete(EvaluationRun).where(
                EvaluationRun.evaluation_run_id
                == ids["evaluation_run_id"]
            )
        )
        await session.execute(
            delete(EvaluationDataset).where(
                EvaluationDataset.dataset_id == ids["dataset_id"]
            )
        )
        await session.execute(
            delete(AgentSpan).where(
                AgentSpan.trace_id == ids["trace_id"]
            )
        )
        await session.execute(
            delete(AgentRun).where(AgentRun.run_id == ids["run_id"])
        )
        await session.execute(
            delete(AgentTrace).where(
                AgentTrace.trace_id == ids["trace_id"]
            )
        )
        await session.execute(
            delete(RagDocument).where(RagDocument.id == ids["rag_id"])
        )
        await session.commit()


async def override_db():
    async with AsyncSessionLocal() as session:
        yield session


async def main():
    suffix = uuid.uuid4().hex[:10]
    ids = await create_fixtures(suffix)
    original_token = settings.ADMIN_API_TOKEN
    original_chat = agent_service.chat
    settings.ADMIN_API_TOKEN = "admin-console-test-token"

    async def fake_admin_chat(**kwargs):
        chat_request = kwargs["request"]
        assert chat_request.user_id == "super-admin"
        assert chat_request.metadata["source"] == "admin_console"
        assert chat_request.metadata["admin_role"] == "super_admin"
        return AgentChatResponse(
            success=True,
            request_id=kwargs["request_id"],
            trace_id=kwargs["trace_id"],
            session_id=chat_request.session_id or "admin-chat-session",
            message="admin-agent-response",
            data={"execution_status": "completed"},
        )

    agent_service.chat = fake_admin_chat

    test_app = FastAPI()
    test_app.add_middleware(TraceMiddleware)
    test_app.state.embedding_space_service = object()
    test_app.state.embedding_space_registry = object()
    test_app.include_router(trace_router)
    test_app.include_router(admin_router)
    test_app.dependency_overrides[get_db] = override_db

    try:
        async with AsyncClient(
            transport=ASGITransport(app=test_app),
            base_url="http://test",
        ) as client:
            unauthorized = await client.get("/admin/session")
            assert unauthorized.status_code == 401
            unauthorized_chat = await client.post(
                "/admin/agent/chat",
                json={"message": "unauthorized"},
            )
            assert unauthorized_chat.status_code == 401

            headers = {
                "Authorization": "Bearer admin-console-test-token"
            }
            session_response = await client.get(
                "/admin/session",
                headers=headers,
            )
            assert session_response.status_code == 200
            assert session_response.json()["auth_enabled"] is True
            assert session_response.json()["role"] == "super_admin"

            admin_chat = await client.post(
                "/admin/agent/chat",
                headers=headers,
                json={
                    "session_id": "admin-chat-session",
                    "message": "hello agent",
                    "metadata": {"channel": "console"},
                },
            )
            assert admin_chat.status_code == 200, admin_chat.text
            assert admin_chat.json()["message"] == "admin-agent-response"
            assert admin_chat.json()["session_id"] == "admin-chat-session"

            dashboard = await client.get(
                "/admin/dashboard?hours=24",
                headers=headers,
            )
            assert dashboard.status_code == 200, dashboard.text
            summary = dashboard.json()["summary"]
            assert summary["trace_count"] >= 1
            assert summary["total_tokens"] >= 42
            assert summary["active_tool_count"] >= 1
            assert summary["rag_document_count"] >= 1
            assert summary["evaluation_run_count"] >= 1

            traces = await client.get(
                f"/traces?query=admin-console-success-{suffix}",
                headers=headers,
            )
            assert traces.status_code == 200
            assert traces.json()["total"] == 1
            assert traces.json()["items"][0]["intent"] == (
                "admin_console_test"
            )

            trace_detail = await client.get(
                f"/traces/{ids['trace_id']}",
                headers=headers,
            )
            assert trace_detail.status_code == 200
            assert len(trace_detail.json()["spans"]) == 1

            tools = await client.get(
                f"/admin/tools?query=admin_tool_{suffix}",
                headers=headers,
            )
            assert tools.status_code == 200
            assert tools.json()["total"] == 1

            rag_documents = await client.get(
                f"/admin/rag/documents?query=admin-rag-{suffix}",
                headers=headers,
            )
            assert rag_documents.status_code == 200
            assert rag_documents.json()["total"] == 1
            assert rag_documents.json()["items"][0]["chunk_count"] == 0

            config = await client.get(
                "/admin/system/config",
                headers=headers,
            )
            assert config.status_code == 200
            serialized = config.text.casefold()
            assert "database_password" not in serialized
            assert "admin-console-test-token" not in serialized
            assert config.json()["application"]["admin_auth_enabled"] is True

        settings.ADMIN_API_TOKEN = ""
        async with AsyncClient(
            transport=ASGITransport(app=test_app),
            base_url="http://test",
        ) as client:
            development_session = await client.get("/admin/session")
            assert development_session.status_code == 200
            assert development_session.json()["auth_enabled"] is False

        print("[PASS] 管理后台鉴权与聚合 API 测试通过")
    finally:
        agent_service.chat = original_chat
        settings.ADMIN_API_TOKEN = original_token
        await cleanup(ids)


if __name__ == "__main__":
    asyncio.run(main())
