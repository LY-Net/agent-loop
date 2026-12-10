"""
真实 MCP 多工具 Tool Loop 集成测试。

链路：
Planner -> ToolLoopHandler -> Tool Discovery -> find_city
-> DeepSeek 决策 -> $tool_result 引用 -> Tool Discovery
-> upcoming_meetings -> DeepSeek final -> 最终回答。

安全约束：
- 只调用 MCP 明确标记为只读、非破坏的工具。
- 不硬编码 tool_id，不把工具名称传给 Dispatcher 参与选择。
- 不输出认证信息或完整远端响应。
- 本测试依赖 PostgreSQL、Embedding Server、DeepSeek 和 OpenCity MCP。
"""

import asyncio
import json

from app.db.session import AsyncSessionLocal
from app.intent.schemas import (
    CoarseIntentResult,
    ExecutionMode,
    IntentCategory,
    IntentFineResult,
    IntentResult,
    IntentStatus,
)
from app.main import app
from app.planner.planner import execution_planner
from app.planner.schemas import PlanStatus, StepStatus, StepType
from app.planner.validation import execution_plan_validator
from app.services.agent_service import AgentService
from app.tools.catalog.runtime import create_tool_runtime
from app.tools.dispatcher import ToolDispatcher
from app.tools.registry import ToolRegistry


USER_INPUT = (
    "请先解析 Salt Lake County, Utah 对应的城市标识，"
    "再查询该地区未来 14 天即将举行的政府会议，并用中文回答。"
)


def build_intent_result() -> IntentResult:
    return IntentResult(
        status=IntentStatus.SUCCESS,
        coarse=CoarseIntentResult(
            category=IntentCategory.DATA_QUERY,
            confidence=0.99,
            need_fine=True,
            reason="需要只读工具完成城市解析和会议查询",
        ),
        fine=IntentFineResult(
            primary_intent="upcoming_city_meetings",
            intent_description="解析城市后查询即将举行的会议",
            confidence=0.99,
            parameters={
                "name": "Salt Lake County",
                "state": "UT",
            },
            required_capabilities=[],
            execution_mode=ExecutionMode.TOOL,
            need_tool=True,
            need_rag=False,
            need_clarification=False,
            reason="第二个工具依赖第一个工具返回的 city_slug",
        ),
        final_intent="upcoming_city_meetings",
        total_confidence=0.99,
        need_clarification=False,
    )


def contains_tool_reference(value) -> bool:
    if isinstance(value, dict):
        if "$tool_result" in value:
            return True
        return any(
            contains_tool_reference(item)
            for item in value.values()
        )

    if isinstance(value, list):
        return any(contains_tool_reference(item) for item in value)

    return False


class RecordingDispatcher(ToolDispatcher):
    def __init__(self, registry):
        super().__init__(registry=registry)
        self.calls = []

    async def dispatch(self, step, context):
        result = await super().dispatch(step, context)
        self.calls.append({
            "step_input": dict(step.input_data or {}),
            "tool_name": result.get("tool_name"),
            "success": result.get("success"),
        })
        return result


async def main():
    print("\n========== REAL MCP MULTI-TOOL LOOP TEST ==========")

    async with app.router.lifespan_context(app):
        async with AsyncSessionLocal() as session:
            runtime_registry = ToolRegistry()
            runtime = create_tool_runtime(
                session=session,
                embedding_space_service=(
                    app.state.embedding_space_service
                ),
                tool_registry=runtime_registry,
            )

            dispatcher = RecordingDispatcher(
                registry=ToolRegistry()
            )

            service = AgentService()
            engine = service._create_execution_engine()

            tool_handler = engine.registry.get_handler(
                StepType.TOOL_CALL
            )
            tool_loop = tool_handler.__self__
            tool_loop.dispatcher = dispatcher
            tool_loop.max_tool_calls = 3

            decisions = []
            original_decide = tool_loop._decide_next_action

            async def record_decision(
                user_input,
                tool_history,
                knowledge_context=None,
            ):
                decision = await original_decide(
                    user_input=user_input,
                    tool_history=tool_history,
                    knowledge_context=knowledge_context,
                )
                decisions.append(decision)
                return decision

            tool_loop._decide_next_action = record_decision

            intent_result = build_intent_result()
            plan = execution_planner.build_plan(
                intent_result,
                USER_INPUT,
            )
            execution_plan_validator.validate(
                intent_result,
                plan,
            )

            initial_tool_step = next(
                step
                for step in plan.steps
                if step.step_type == StepType.TOOL_CALL
            )

            assert "tool_id" not in initial_tool_step.input_data
            assert "tool_name" not in initial_tool_step.input_data

            executed = await engine.execute(
                plan=plan,
                user_input=USER_INPUT,
                shared_data={
                    ToolDispatcher.RUNTIME_CONTEXT_KEY: runtime,
                },
            )

            assert executed.status == PlanStatus.COMPLETED
            assert initial_tool_step.status == StepStatus.SUCCESS

            loop_result = initial_tool_step.output_data

            assert loop_result["loop_status"] == "completed"
            assert loop_result["stop_reason"] == "final"
            assert loop_result["tool_call_count"] == 2
            assert loop_result["failed_tool_calls"] == 0

            assert [
                call["tool_name"] for call in dispatcher.calls
            ] == [
                "find_city",
                "upcoming_meetings",
            ]

            assert all(
                call["success"] is True
                for call in dispatcher.calls
            )

            assert "tool_id" not in dispatcher.calls[1]["step_input"]
            assert "tool_name" not in dispatcher.calls[1]["step_input"]

            resolved_city = (
                dispatcher.calls[1]["step_input"]
                ["arguments"]["city"]
            )
            assert resolved_city == "salt-lake-county-ut"
            assert not contains_tool_reference(
                dispatcher.calls[1]["step_input"]["arguments"]
            )

            assert len(decisions) == 2
            assert decisions[0].get("action") == "call_tool"
            assert decisions[0].get("in_your_plan", True) is True
            assert contains_tool_reference(
                decisions[0].get("arguments")
            )
            assert decisions[1].get("action") == "final"

            generation_step = next(
                step
                for step in executed.steps
                if step.step_type == StepType.LLM_GENERATION
            )
            answer = generation_step.output_data.get("answer")
            assert isinstance(answer, str) and answer.strip()

            summary = {
                "plan_status": executed.status.value,
                "tool_names": [
                    call["tool_name"]
                    for call in dispatcher.calls
                ],
                "resolved_city": resolved_city,
                "stop_reason": loop_result["stop_reason"],
                "answer_preview": answer[:300],
            }

            print(json.dumps(
                summary,
                ensure_ascii=False,
                indent=2,
            ))

    print("\nREAL MCP MULTI-TOOL LOOP: ALL TESTS PASSED")


if __name__ == "__main__":
    asyncio.run(main())
