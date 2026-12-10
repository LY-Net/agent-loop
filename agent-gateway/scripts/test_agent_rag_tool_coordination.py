"""Agent RAG、Tool Loop 与最终生成的协同回归测试。

本测试不连接数据库、真实 Embedding、MCP 或 LLM。
"""

import asyncio
from types import SimpleNamespace

from app.core.config import settings
from app.executor.context import ExecutionContext
from app.executor.executor import ExecutionEngine
from app.executor.llm_handler import LLMGenerationHandler
from app.executor.rag_handler import RagRetrievalHandler
from app.executor.registry import ExecutorRegistry
from app.executor.tool_loop import ToolLoopHandler
from app.intent.schemas import (
    CoarseIntentResult,
    ExecutionMode,
    IntentCategory,
    IntentFineResult,
    IntentResult,
    IntentStatus,
)
from app.planner.planner import execution_planner
from app.planner.schemas import PlanStatus, StepStatus, StepType
from app.rag.schemas import RagSearchResponse, RagSearchResult
from app.services.agent_service import AgentService


USER_INPUT = "根据内部发布规范查询上海当前发布状态"


class FakeRagService:
    def __init__(self, response=None, error=None):
        self.response = response
        self.error = error
        self.requests = []

    async def search(self, request):
        self.requests.append(request)

        if self.error is not None:
            raise self.error

        return self.response


class FakeDispatcher:
    def __init__(self):
        self.calls = []

    async def dispatch(self, step, context):
        self.calls.append(step)
        return {
            "tool_name": "query_release_status",
            "tool_id": "query-release-status-id",
            "provider_type": "mock",
            "success": True,
            "result": {"city": "上海", "status": "ready"},
            "normalized_result": {
                "success": True,
                "data": {"city": "上海", "status": "ready"},
                "content": [],
                "text": [],
                "parsed_content": [],
                "is_error": False,
            },
        }


class KnowledgeAwareToolLoop(ToolLoopHandler):
    def __init__(self, dispatcher):
        super().__init__(dispatcher=dispatcher, max_tool_calls=2)
        self.received_knowledge_context = None

    async def _decide_next_action(
        self,
        user_input,
        tool_history,
        knowledge_context=None,
    ):
        self.received_knowledge_context = knowledge_context
        return {
            "action": "final",
            "in_your_plan": True,
        }


class FakeFinalLLM:
    def __init__(self):
        self.messages = None

    async def chat(self, messages, temperature=0.2, max_tokens=None):
        self.messages = messages
        return SimpleNamespace(
            content="上海当前状态为 ready，符合内部发布规范。",
            model="mock-rag-tool-model",
            prompt_tokens=80,
            completion_tokens=20,
            total_tokens=100,
            finish_reason="stop",
        )


def build_hybrid_intent():
    return IntentResult(
        status=IntentStatus.SUCCESS,
        coarse=CoarseIntentResult(
            category=IntentCategory.DATA_QUERY,
            candidates=[],
            confidence=0.96,
            need_fine=True,
            reason="需要同时检索规范和查询当前状态",
        ),
        fine=IntentFineResult(
            primary_intent="release_status_query",
            intent_description="结合内部规范查询发布状态",
            confidence=0.96,
            parameters={"city": "上海"},
            required_capabilities=["release_status_read"],
            execution_mode=ExecutionMode.HYBRID,
            need_rag=True,
            need_tool=True,
            reason="知识规则与实时状态缺一不可",
        ),
        final_intent="release_status_query",
        total_confidence=0.96,
    )


def build_rag_response(content="发布前必须完成只读状态检查。"):
    return RagSearchResponse(
        query=USER_INPUT,
        results=[
            RagSearchResult(
                document_id="release-handbook",
                title="内部发布手册",
                source="internal-handbook.md",
                chunk_index=0,
                content=content,
                similarity=0.93,
                rrf_score=0.04,
                matched_by=["vector", "fts"],
            )
        ],
    )


async def test_hybrid_execution_chain():
    plan = execution_planner.build_plan(
        build_hybrid_intent(),
        USER_INPUT,
    )
    assert [step.step_type for step in plan.steps] == [
        StepType.RAG_RETRIEVAL,
        StepType.TOOL_CALL,
        StepType.LLM_GENERATION,
    ]

    rag_step, tool_step, final_step = plan.steps
    assert tool_step.depends_on == [rag_step.step_id]
    assert final_step.depends_on == [
        rag_step.step_id,
        tool_step.step_id,
    ]

    rag_service = FakeRagService(build_rag_response())
    dispatcher = FakeDispatcher()
    tool_loop = KnowledgeAwareToolLoop(dispatcher)
    final_llm = FakeFinalLLM()
    llm_handler = LLMGenerationHandler(llm_client=final_llm)

    registry = ExecutorRegistry()
    registry.register(
        StepType.RAG_RETRIEVAL,
        RagRetrievalHandler().handle,
    )
    registry.register(StepType.TOOL_CALL, tool_loop.handle)
    registry.register(StepType.LLM_GENERATION, llm_handler.handle)

    result = await ExecutionEngine(registry=registry).execute(
        plan=plan,
        user_input=USER_INPUT,
        shared_data={
            RagRetrievalHandler.RUNTIME_CONTEXT_KEY: rag_service,
        },
    )

    assert result.status == PlanStatus.COMPLETED
    assert all(step.status == StepStatus.SUCCESS for step in plan.steps)
    assert len(dispatcher.calls) == 1
    assert tool_loop.received_knowledge_context
    knowledge = tool_loop.received_knowledge_context[0]
    assert knowledge["results"][0]["title"] == "内部发布手册"
    assert knowledge["results"][0]["source"] == "internal-handbook.md"

    prompt = final_llm.messages[1]["content"]
    assert "内部发布手册" in prompt
    assert "internal-handbook.md" in prompt
    assert "发布前必须完成只读状态检查" in prompt
    assert final_step.output_data["knowledge_status"] == {
        "retrieved_chunks": 1,
        "has_knowledge_context": True,
        "sources": ["internal-handbook.md"],
    }


async def test_rag_output_limits_and_empty_results():
    long_content = "知识片段：" + (
        "A" * (settings.AGENT_RAG_MAX_CONTENT_CHARS + 100)
    )
    long_service = FakeRagService(build_rag_response(long_content))
    handler = RagRetrievalHandler()
    rag_step = execution_planner.build_plan(
        build_hybrid_intent(),
        USER_INPUT,
    ).steps[0]
    context = ExecutionContext(
        user_input=USER_INPUT,
        shared_data={
            RagRetrievalHandler.RUNTIME_CONTEXT_KEY: long_service,
        },
    )

    output = await handler.handle(rag_step, context)
    total_chars = sum(len(item["content"]) for item in output["results"])
    assert total_chars == settings.AGENT_RAG_MAX_CONTENT_CHARS
    assert output["content_truncated"] is True
    assert long_service.requests[0].top_k == settings.AGENT_RAG_TOP_K

    empty_service = FakeRagService(RagSearchResponse(
        query=USER_INPUT,
        results=[],
    ))
    context.shared_data[
        RagRetrievalHandler.RUNTIME_CONTEXT_KEY
    ] = empty_service
    empty_output = await handler.handle(rag_step, context)
    assert empty_output["success"] is True
    assert empty_output["result_count"] == 0
    assert empty_output["results"] == []


async def test_rag_failure_skips_dependents():
    plan = execution_planner.build_plan(
        build_hybrid_intent(),
        USER_INPUT,
    )
    calls = []

    async def must_not_run(step, context):
        calls.append(step.step_type)
        raise AssertionError("RAG 失败后不应执行依赖步骤")

    registry = ExecutorRegistry()
    registry.register(
        StepType.RAG_RETRIEVAL,
        RagRetrievalHandler().handle,
    )
    registry.register(StepType.TOOL_CALL, must_not_run)
    registry.register(StepType.LLM_GENERATION, must_not_run)

    result = await ExecutionEngine(registry=registry).execute(
        plan=plan,
        user_input=USER_INPUT,
        shared_data={
            RagRetrievalHandler.RUNTIME_CONTEXT_KEY: FakeRagService(
                error=RuntimeError("模拟知识库不可用")
            ),
        },
    )

    assert result.status == PlanStatus.FAILED
    assert plan.steps[0].status == StepStatus.FAILED
    assert plan.steps[1].status == StepStatus.SKIPPED
    assert plan.steps[2].status == StepStatus.SKIPPED
    assert calls == []


async def main():
    service_engine = AgentService()._create_execution_engine()
    assert service_engine.registry.has_handler(StepType.RAG_RETRIEVAL)

    await test_hybrid_execution_chain()
    await test_rag_output_limits_and_empty_results()
    await test_rag_failure_skips_dependents()
    print("[PASS] Agent RAG 与 Tool Discovery 协同测试通过")


if __name__ == "__main__":
    asyncio.run(main())
