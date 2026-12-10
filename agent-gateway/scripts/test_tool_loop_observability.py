"""
Tool Loop 可观测性数据库回归测试。

覆盖：
1. Planner、Tool Loop、模型决策、工具发现、工具执行和最终生成 Span。
2. Span 父子关系、状态、结束时间和耗时。
3. 工具参数中的敏感字段脱敏。

测试只执行本地内置只读工具，不访问真实 LLM 或外部服务。
每次使用唯一 trace_id，并在 finally 中精确清理测试记录。
"""

import asyncio
import json
import uuid

from pydantic import BaseModel
from sqlalchemy import delete, select

from app.db.session import AsyncSessionLocal
from app.executor.executor import ExecutionEngine
from app.executor.llm_handler import LLMGenerationHandler
from app.executor.registry import ExecutorRegistry
from app.executor.tool_loop import ToolLoopHandler
from app.llm.client import LLMResponse
from app.models.observability import (
    AgentEvent,
    AgentRun,
    AgentSpan,
    AgentTrace,
)
from app.observability.context import (
    reset_execution_context,
    set_execution_context,
)
from app.observability.recorder import (
    SpanRecorder,
    observe_span,
    sanitize_observation_data,
)
from app.planner.schemas import (
    ExecutionPlan,
    ExecutionStep,
    PlanStatus,
    StepType,
)
from app.tools.dispatcher import ToolDispatcher
from app.tools.registry import ToolRegistry
from app.tools.schemas import ToolDefinition


class CityQueryInput(BaseModel):
    city: str
    api_key: str


class FinalDecisionToolLoop(ToolLoopHandler):
    async def _decide_next_action(
        self,
        user_input,
        tool_history,
        knowledge_context=None,
    ):
        return {
            "action": "final",
            "in_your_plan": True,
        }


class MockFinalLLM:
    async def chat(self, messages, temperature=0.2, max_tokens=None):
        return LLMResponse(
            content="上海的只读查询已完成。",
            model="mock-observability-model",
            prompt_tokens=12,
            completion_tokens=8,
            total_tokens=20,
            finish_reason="stop",
        )


async def query_city(arguments, context):
    return {
        "city": arguments.city,
        "result": "read-only-ok",
    }


async def create_trace_records(trace_id: str, run_id: str) -> None:
    async with AsyncSessionLocal() as session:
        session.add(AgentTrace(
            trace_id=trace_id,
            request_id=str(uuid.uuid4()),
            user_id="observability-test-user",
            session_id=f"observability-test-{trace_id}",
            status="running",
            input_data={"source": "test_tool_loop_observability"},
        ))
        await session.flush()

        session.add(AgentRun(
            run_id=run_id,
            trace_id=trace_id,
            agent_name="observability-test-agent",
            status="running",
            input_data={"source": "test_tool_loop_observability"},
        ))
        await session.commit()


async def cleanup_trace_records(trace_id: str) -> None:
    async with AsyncSessionLocal() as session:
        await session.execute(
            delete(AgentEvent).where(AgentEvent.trace_id == trace_id)
        )
        await session.execute(
            delete(AgentSpan).where(AgentSpan.trace_id == trace_id)
        )
        await session.execute(
            delete(AgentRun).where(AgentRun.trace_id == trace_id)
        )
        await session.execute(
            delete(AgentTrace).where(AgentTrace.trace_id == trace_id)
        )
        await session.commit()


async def load_spans(trace_id: str) -> list[AgentSpan]:
    async with AsyncSessionLocal() as session:
        result = await session.scalars(
            select(AgentSpan)
            .where(AgentSpan.trace_id == trace_id)
            .order_by(AgentSpan.started_at, AgentSpan.span_name)
        )
        return list(result.all())


async def main():
    trace_id = str(uuid.uuid4())
    run_id = str(uuid.uuid4())
    context_tokens = None

    try:
        sanitized_sample = sanitize_observation_data({
            "authorization": "Bearer direct-secret",
            "message": (
                "api_key=inline-secret, "
                "\"access_token\": \"quoted-secret\", "
                "test@example.com, 13800138000"
            ),
        })
        serialized_sample = json.dumps(
            sanitized_sample,
            ensure_ascii=False,
        )
        assert "direct-secret" not in serialized_sample
        assert "inline-secret" not in serialized_sample
        assert "quoted-secret" not in serialized_sample
        assert "test@example.com" not in serialized_sample
        assert "13800138000" not in serialized_sample

        await create_trace_records(trace_id, run_id)
        context_tokens = set_execution_context(trace_id, run_id)

        tool_registry = ToolRegistry()
        tool_registry.register(ToolDefinition(
            name="query_city_read_only",
            description="查询城市只读测试数据",
            input_model=CityQueryInput,
            handler=query_city,
            capabilities=["city_read"],
            metadata={"provider_type": "builtin"},
        ))

        dispatcher = ToolDispatcher(registry=tool_registry)
        tool_loop = FinalDecisionToolLoop(
            dispatcher=dispatcher,
            max_tool_calls=2,
        )
        llm_handler = LLMGenerationHandler(
            llm_client=MockFinalLLM()
        )

        executor_registry = ExecutorRegistry()
        executor_registry.register(
            StepType.TOOL_CALL,
            tool_loop.handle,
        )
        executor_registry.register(
            StepType.LLM_GENERATION,
            llm_handler.handle,
        )
        engine = ExecutionEngine(registry=executor_registry)

        async with SpanRecorder(
            "agent_loop",
            "agent",
            {"message": "查询上海的只读城市数据"},
        ) as root_span:
            async with observe_span(
                "planner",
                "planner",
                {"intent": "city_query"},
            ) as planner_span:
                tool_step = ExecutionStep(
                    step_type=StepType.TOOL_CALL,
                    name="query_city",
                    description="查询城市",
                    input_data={
                        "tool_name": "query_city_read_only",
                        "query": "查询上海的只读城市数据",
                        "arguments": {
                            "city": "上海",
                            "api_key": "must-never-appear-in-trace",
                        },
                    },
                )
                final_step = ExecutionStep(
                    step_type=StepType.LLM_GENERATION,
                    name="final_answer",
                    depends_on=[tool_step.step_id],
                )
                plan = ExecutionPlan(
                    intent_name="city_query",
                    execution_mode="tool",
                    steps=[tool_step, final_step],
                )
                planner_span.set_output({
                    "plan_id": plan.plan_id,
                    "step_count": len(plan.steps),
                })

            executed = await engine.execute(
                plan=plan,
                user_input="查询上海的只读城市数据",
                run_id=run_id,
                trace_id=trace_id,
            )
            root_span.set_output({
                "plan_status": executed.status,
            })

        assert executed.status == PlanStatus.COMPLETED

        spans = await load_spans(trace_id)
        spans_by_name = {span.span_name: span for span in spans}
        expected_names = {
            "agent_loop",
            "planner",
            "tool_loop",
            "tool_discovery",
            "tool_execution",
            "tool_loop.llm_decision",
            "llm_generation",
        }

        assert expected_names == set(spans_by_name), (
            f"Span 集合不符合预期: {sorted(spans_by_name)}"
        )

        root = spans_by_name["agent_loop"]
        tool_loop_span = spans_by_name["tool_loop"]

        assert root.parent_span_id is None
        assert spans_by_name["planner"].parent_span_id == root.span_id
        assert tool_loop_span.parent_span_id == root.span_id
        assert spans_by_name["llm_generation"].parent_span_id == root.span_id

        for child_name in (
            "tool_discovery",
            "tool_execution",
            "tool_loop.llm_decision",
        ):
            assert (
                spans_by_name[child_name].parent_span_id
                == tool_loop_span.span_id
            )

        for span in spans:
            assert span.status == "success", span.span_name
            assert span.ended_at is not None, span.span_name
            assert span.duration_ms is not None, span.span_name
            assert span.duration_ms >= 0, span.span_name

        execution_input = spans_by_name["tool_execution"].input_data
        assert execution_input["arguments"]["api_key"] == "<redacted>"

        serialized_spans = json.dumps(
            [
                {
                    "input": span.input_data,
                    "output": span.output_data,
                }
                for span in spans
            ],
            ensure_ascii=False,
            default=str,
        )
        assert "must-never-appear-in-trace" not in serialized_spans

        print("Tool Loop observability test passed")
        print("trace spans:", sorted(spans_by_name))
        print("sensitive arguments: redacted")

    finally:
        if context_tokens is not None:
            reset_execution_context(context_tokens)
        await cleanup_trace_records(trace_id)


if __name__ == "__main__":
    asyncio.run(main())
