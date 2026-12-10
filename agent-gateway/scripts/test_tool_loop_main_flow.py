"""
Tool Loop 主流程与安全边界回归测试。

覆盖：
1. AgentService 创建的正式 ExecutionEngine 注册 ToolLoopHandler。
2. 正式装配路径可以连续执行两个工具并生成最终回答。
3. Planner、LLM 决策和结构化工具结果三处 in_your_plan=false 防护。
4. 动态 clarify 会把 ExecutionPlan 切换为 NEED_CLARIFICATION。
5. max_tool_calls、重复调用和非法决策结构受到限制。
6. 动态澄清状态使用 AgentService 的统一会话保存入口。
7. 未标记只读的 MCP 工具默认要求确认。

本测试不连接数据库、Embedding、真实 MCP 或真实 LLM。
"""

import asyncio
from types import SimpleNamespace

import app.services.agent_service as agent_service_module

from app.executor.context import ExecutionContext
from app.executor.executor import ExecutionEngine
from app.executor.registry import ExecutorRegistry
from app.executor.tool_loop import ToolLoopHandler
from app.planner.schemas import (
    ExecutionPlan,
    ExecutionStep,
    PlanStatus,
    StepStatus,
    StepType,
)
from app.services.agent_service import AgentService
from app.tools.catalog.adapter import MCPToolAdapter
from app.tools.providers.mcp import MCPProvider
from app.tools.registry import ToolRegistry


def build_tool_result(name, data, success=True):
    return {
        "tool_name": name,
        "tool_id": f"{name}-id",
        "provider_type": "mcp",
        "success": success,
        "result": data,
        "normalized_result": {
            "success": success,
            "data": data if success else None,
            "content": [],
            "text": [] if success else [str(data)],
            "parsed_content": [],
            "is_error": not success,
        },
    }


class MockDispatcher:
    def __init__(self, results):
        self.results = list(results)
        self.calls = []

    async def dispatch(self, step, context):
        self.calls.append(step)

        if not self.results:
            raise AssertionError("MockDispatcher 没有更多预设结果")

        return self.results.pop(0)


class MockDecisionLoop(ToolLoopHandler):
    def __init__(self, dispatcher, decisions, max_tool_calls=5):
        super().__init__(
            dispatcher=dispatcher,
            max_tool_calls=max_tool_calls,
        )
        self.decisions = list(decisions)

    async def _decide_next_action(
        self,
        user_input,
        tool_history,
        knowledge_context=None,
    ):
        if not self.decisions:
            raise AssertionError("没有更多预设 Tool Loop 决策")

        return self.decisions.pop(0)


def build_tool_step(**extra_input):
    input_data = {
        "query": "查找城市并查询近期会议",
        "arguments": {"city": "Salt Lake County"},
        "required_capabilities": [],
    }
    input_data.update(extra_input)

    return ExecutionStep(
        step_type=StepType.TOOL_CALL,
        name="initial_tool",
        description="执行第一个只读查询工具",
        input_data=input_data,
    )


async def test_agent_service_wiring_and_two_tool_flow():
    service = AgentService()
    engine = service._create_execution_engine()

    tool_handler = engine.registry.get_handler(
        StepType.TOOL_CALL
    )
    tool_loop = tool_handler.__self__

    assert isinstance(tool_loop, ToolLoopHandler)

    dispatcher = MockDispatcher([
        build_tool_result(
            "find_city",
            {"city_slug": "salt-lake-county"},
        ),
        build_tool_result(
            "upcoming_meetings",
            {"meetings": [{"title": "Council Meeting"}]},
        ),
    ])

    decisions = [
        {
            "action": "call_tool",
            "in_your_plan": True,
            "tool_query": "查询该城市近期会议",
            "arguments": {
                "city_slug": {
                    "$tool_result": {
                        "call_index": 1,
                        "path": ["data", "city_slug"],
                    }
                }
            },
            "required_capabilities": [],
        },
        {
            "action": "final",
            "in_your_plan": True,
        },
    ]

    async def decide_next_action(
        user_input,
        tool_history,
        knowledge_context=None,
    ):
        return decisions.pop(0)

    tool_loop.dispatcher = dispatcher
    tool_loop._decide_next_action = decide_next_action

    async def final_handler(step, context):
        tool_output = context.get_step_output(
            str(step.depends_on[0])
        )
        assert tool_output["tool_call_count"] == 2
        return {"answer": "查询完成"}

    engine.registry.register(
        StepType.LLM_GENERATION,
        final_handler,
    )

    tool_step = build_tool_step()
    final_step = ExecutionStep(
        step_type=StepType.LLM_GENERATION,
        name="final_answer",
        depends_on=[tool_step.step_id],
    )
    plan = ExecutionPlan(
        intent_name="city_meetings",
        execution_mode="tool",
        steps=[tool_step, final_step],
    )

    result = await engine.execute(
        plan=plan,
        user_input="Salt Lake County 最近有什么会议？",
    )

    assert result.status == PlanStatus.COMPLETED
    assert len(dispatcher.calls) == 2
    assert (
        dispatcher.calls[1].input_data["arguments"]["city_slug"]
        == "salt-lake-county"
    )
    assert final_step.output_data["answer"] == "查询完成"


async def test_in_your_plan_guards():
    first_dispatcher = MockDispatcher([])
    first_loop = MockDecisionLoop(first_dispatcher, [])

    first_result = await first_loop.handle(
        build_tool_step(in_your_plan=False),
        ExecutionContext(user_input="测试首次计划边界"),
    )

    assert first_result["stop_reason"] == "out_of_plan"
    assert first_result["tool_call_count"] == 0
    assert len(first_dispatcher.calls) == 0

    next_dispatcher = MockDispatcher([
        build_tool_result("first_tool", {"value": 1})
    ])
    next_loop = MockDecisionLoop(
        next_dispatcher,
        [
            {
                "action": "call_tool",
                "in_your_plan": False,
                "tool_query": "执行计划外工具",
                "arguments": {},
                "required_capabilities": [],
            }
        ],
    )

    next_result = await next_loop.handle(
        build_tool_step(),
        ExecutionContext(user_input="测试后续计划边界"),
    )

    assert next_result["stop_reason"] == "out_of_plan"
    assert next_result["tool_call_count"] == 1
    assert len(next_dispatcher.calls) == 1

    result_dispatcher = MockDispatcher([
        build_tool_result(
            "find_city",
            {
                "matches": [
                    {
                        "city_slug": "unsupported-city",
                        "in_your_plan": False,
                    }
                ]
            },
        )
    ])
    result_loop = MockDecisionLoop(result_dispatcher, [])

    result_guard = await result_loop.handle(
        build_tool_step(),
        ExecutionContext(user_input="测试工具结果计划边界"),
    )

    assert result_guard["stop_reason"] == "out_of_plan"
    assert result_guard["tool_call_count"] == 1
    assert len(result_dispatcher.calls) == 1

    assert ToolLoopHandler._result_is_out_of_plan({
        "success": True,
        "output": {
            "data": {
                "matches": [
                    {"in_your_plan": False},
                    {"in_your_plan": True},
                ]
            }
        },
    }) is False


async def test_dynamic_clarification_stops_plan():
    dispatcher = MockDispatcher([
        build_tool_result("find_city", {"matches": []})
    ])
    tool_loop = MockDecisionLoop(
        dispatcher,
        [
            {
                "action": "clarify",
                "in_your_plan": True,
                "question": "请确认需要查询的城市。",
            }
        ],
    )

    async def should_not_run(step, context):
        raise AssertionError("动态澄清后不应执行最终生成步骤")

    registry = ExecutorRegistry()
    registry.register(StepType.TOOL_CALL, tool_loop.handle)
    registry.register(StepType.LLM_GENERATION, should_not_run)

    tool_step = build_tool_step()
    final_step = ExecutionStep(
        step_type=StepType.LLM_GENERATION,
        name="final_answer",
        depends_on=[tool_step.step_id],
    )
    plan = ExecutionPlan(
        intent_name="city_meetings",
        execution_mode="tool",
        steps=[tool_step, final_step],
    )

    result = await ExecutionEngine(registry=registry).execute(
        plan=plan,
        user_input="查询近期会议",
    )

    assert result.status == PlanStatus.NEED_CLARIFICATION
    assert result.need_clarification is True
    assert result.clarification_question == "请确认需要查询的城市。"
    assert tool_step.status == StepStatus.SUCCESS
    assert final_step.status == StepStatus.SKIPPED

    api_result = AgentService._build_execution_result(
        execution_plan=result,
        intent_data={"final_intent": "city_meetings"},
    )
    assert api_result["execution_status"] == "need_clarification"


async def test_loop_limits_and_decision_validation():
    max_dispatcher = MockDispatcher([
        build_tool_result("first_tool", {"value": 1}),
        build_tool_result("second_tool", {"value": 2}),
    ])
    max_loop = MockDecisionLoop(
        max_dispatcher,
        [
            {
                "action": "call_tool",
                "tool_query": "第二个工具",
                "arguments": {},
                "required_capabilities": [],
            }
        ],
        max_tool_calls=2,
    )

    max_result = await max_loop.handle(
        build_tool_step(),
        ExecutionContext(user_input="测试最大调用次数"),
    )

    assert max_result["stop_reason"] == "max_tool_calls"
    assert max_result["tool_call_count"] == 2
    assert len(max_dispatcher.calls) == 2

    duplicate_dispatcher = MockDispatcher([
        build_tool_result("first_tool", {"value": 1})
    ])
    duplicate_loop = MockDecisionLoop(
        duplicate_dispatcher,
        [
            {
                "action": "call_tool",
                "tool_query": "查找城市并查询近期会议",
                "arguments": {"city": "Salt Lake County"},
                "required_capabilities": [],
            }
        ],
    )

    duplicate_result = await duplicate_loop.handle(
        build_tool_step(),
        ExecutionContext(user_input="测试重复调用"),
    )

    assert duplicate_result["stop_reason"] == "duplicate_call"
    assert len(duplicate_dispatcher.calls) == 1

    invalid_decisions = [
        {"action": "unsupported"},
        {"action": "call_tool"},
        {"action": "clarify", "question": "   "},
        {"action": "final", "unexpected": True},
        {"action": "final", "in_your_plan": "false"},
    ]

    for decision in invalid_decisions:
        try:
            ToolLoopHandler._validate_decision(decision)
        except ValueError:
            pass
        else:
            raise AssertionError(
                f"非法决策未被拒绝：{decision}"
            )

    try:
        ToolLoopHandler._parse_json("not-json")
    except ValueError:
        pass
    else:
        raise AssertionError("非法 JSON 未被拒绝")

    invalid_loop_dispatcher = MockDispatcher([
        build_tool_result("first_tool", {"value": 1})
    ])
    invalid_loop = MockDecisionLoop(
        invalid_loop_dispatcher,
        [{"action": "unsupported"}],
    )

    invalid_loop_result = await invalid_loop.handle(
        build_tool_step(),
        ExecutionContext(user_input="测试非法决策安全停止"),
    )

    assert invalid_loop_result["success"] is False
    assert invalid_loop_result["loop_status"] == "failed"
    assert invalid_loop_result["stop_reason"] == "invalid_decision"
    assert invalid_loop_result["tool_call_count"] == 1
    assert invalid_loop_result["tool_calls"][0]["success"] is True
    assert invalid_loop_result["has_loop_error"] is True

    invalid_arguments_dispatcher = MockDispatcher([
        build_tool_result("first_tool", {"value": 1})
    ])
    invalid_arguments_loop = MockDecisionLoop(
        invalid_arguments_dispatcher,
        [
            {
                "action": "call_tool",
                "tool_query": "引用不存在的字段",
                "arguments": {
                    "value": {
                        "$tool_result": {
                            "call_index": 1,
                            "path": ["data", "missing"],
                        }
                    }
                },
                "required_capabilities": [],
            }
        ],
    )

    invalid_arguments_result = await invalid_arguments_loop.handle(
        build_tool_step(),
        ExecutionContext(user_input="测试非法结果引用安全停止"),
    )

    assert invalid_arguments_result["success"] is False
    assert invalid_arguments_result["stop_reason"] == "invalid_arguments"
    assert invalid_arguments_result["tool_call_count"] == 1
    assert len(invalid_arguments_dispatcher.calls) == 1


async def test_clarification_session_helper():
    original_session_factory = agent_service_module.AsyncSessionLocal
    original_repository = agent_service_module.AgentSessionRepository

    class FakeSession:
        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc_value, traceback):
            return False

    class FakeRepository:
        saved = None

        def __init__(self, session):
            self.exists = False

        async def get_by_session_id(self, session_id, user_id):
            return object() if self.exists else None

        async def create_session(
            self,
            user_id,
            session_id,
            context_data,
        ):
            self.exists = True
            return object()

        async def save_clarification(
            self,
            session_id,
            user_id,
            context_data,
            pending_clarification,
        ):
            FakeRepository.saved = {
                "context_data": context_data,
                "pending": pending_clarification,
            }
            return object()

    agent_service_module.AsyncSessionLocal = lambda: FakeSession()
    agent_service_module.AgentSessionRepository = FakeRepository

    try:
        service = AgentService()
        context = await service._save_clarification_state(
            session_id="session-1",
            user_id="user-1",
            original_message="查询会议",
            intent_name="city_meetings",
            question="请确认城市。",
            known_parameters={},
            required_capabilities=["meeting_search"],
        )
    finally:
        agent_service_module.AsyncSessionLocal = original_session_factory
        agent_service_module.AgentSessionRepository = original_repository

    assert context["original_message"] == "查询会议"
    assert FakeRepository.saved["pending"]["question"] == "请确认城市。"


async def test_mcp_read_only_policy():
    normalized = MCPProvider._normalize_tool({
        "name": "readonly_query",
        "description": "只读查询",
        "inputSchema": {"type": "object", "properties": {}},
        "annotations": {"readOnlyHint": True},
    })

    assert (
        normalized["metadata"]["annotations"]["readOnlyHint"]
        is True
    )

    class MockTextContent:
        def model_dump(self, **kwargs):
            return {
                "type": "text",
                "text": '{"city_slug":"salt-lake-county-ut"}',
            }

    normalized_result = MCPProvider._normalize_result(
        SimpleNamespace(
            structured_content={},
            content=[MockTextContent()],
            is_error=False,
        )
    )

    assert normalized_result["structured_content"] == {}
    assert normalized_result["content"] == [
        {
            "type": "text",
            "text": '{"city_slug":"salt-lake-county-ut"}',
        }
    ]

    tools = {
        "read": SimpleNamespace(
            tool_id="read",
            server_id="server-1",
            provider_type="mcp",
            name="readonly_query",
            description="只读查询",
            input_schema={"type": "object", "properties": {}},
            capabilities=[],
            metadata={"annotations": {"readOnlyHint": True}},
            source_key="mcp:server-1:readonly_query",
        ),
        "unknown": SimpleNamespace(
            tool_id="unknown",
            server_id="server-1",
            provider_type="mcp",
            name="unknown_action",
            description="未声明安全属性的操作",
            input_schema={"type": "object", "properties": {}},
            capabilities=[],
            metadata={},
            source_key="mcp:server-1:unknown_action",
        ),
    }

    class FakeCatalogService:
        async def load_tool(self, tool_id):
            return tools[tool_id]

        async def get_server(self, server_id):
            return SimpleNamespace(
                name="mock-server",
                status="connected",
                server_url="https://example.com/mcp",
                connection_config={"transport": "streamable_http"},
                authentication_ref=None,
            )

    adapter = MCPToolAdapter(
        catalog_service=FakeCatalogService(),
        tool_registry=ToolRegistry(),
        mcp_provider=SimpleNamespace(),
    )

    read_tool = await adapter.load_tool("read")
    unknown_tool = await adapter.load_tool("unknown")

    assert read_tool.requires_confirmation is False
    assert read_tool.metadata["read_only"] is True
    assert unknown_tool.requires_confirmation is True
    assert unknown_tool.metadata["read_only"] is False
    assert MCPToolAdapter._is_read_only_tool({
        "annotations": {
            "readOnlyHint": True,
            "destructiveHint": True,
        }
    }) is False

    try:
        from app.tools.dispatcher import ToolDispatcher

        ToolDispatcher._check_confirmation(
            unknown_tool,
            SimpleNamespace(shared_data={}),
        )
    except PermissionError:
        pass
    else:
        raise AssertionError("未标记只读的 MCP 工具未要求确认")


async def main():
    await test_agent_service_wiring_and_two_tool_flow()
    await test_in_your_plan_guards()
    await test_dynamic_clarification_stops_plan()
    await test_loop_limits_and_decision_validation()
    await test_clarification_session_helper()
    await test_mcp_read_only_policy()

    print("[PASS] AgentService 正式装配 ToolLoopHandler")
    print("[PASS] 两工具连续调用及结果引用")
    print("[PASS] in_your_plan 三层调用边界")
    print("[PASS] 动态澄清状态传播")
    print("[PASS] 最大调用、重复调用和非法决策防护")
    print("[PASS] 澄清会话统一保存入口")
    print("[PASS] MCP 未标记只读时默认要求确认")
    print("\nTOOL LOOP MAIN FLOW: ALL TESTS PASSED")


if __name__ == "__main__":
    asyncio.run(main())
