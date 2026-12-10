
"""
Agent Tool Failure Flow 集成测试

测试完整链路：

1. Tool Loop 首次工具调用失败，替代工具调用成功。
2. Tool Loop 所有工具调用均失败。
3. LLMGenerationHandler 正确统计工具执行状态。
4. LLMGenerationHandler 将工具失败处理规则传递给 LLM。
5. 工具错误不会被当成有效业务数据。

不连接真实 MCP Server，不调用真实 DeepSeek API。
"""

import asyncio
from types import SimpleNamespace

from app.executor.context import ExecutionContext
from app.executor.llm_handler import LLMGenerationHandler
from app.executor.tool_loop import ToolLoopHandler
from app.planner.schemas import ExecutionStep, StepType


# ============================================================
# 1. Mock Dispatcher
# ============================================================

class MockDispatcher:
    """
    按顺序返回预设的工具执行结果。
    """

    def __init__(self, results):
        self.results = list(results)
        self.call_count = 0

    async def dispatch(self, step, context):
        if self.call_count >= len(self.results):
            raise AssertionError(
                "MockDispatcher 没有预设更多工具执行结果"
            )

        result = self.results[self.call_count]
        self.call_count += 1

        return result


# ============================================================
# 2. Mock Tool Loop
# ============================================================

class MockDecisionToolLoop(ToolLoopHandler):
    """
    使用预设决策代替真实 LLM 决策。

    保留 ToolLoopHandler 原有的工具调度逻辑。
    """

    def __init__(self, dispatcher, decisions):
        super().__init__(
            dispatcher=dispatcher,
            max_tool_calls=5,
        )
        self.decisions = list(decisions)

    async def _decide_next_action(
        self,
        user_input,
        tool_history,
        knowledge_context=None,
    ):
        if not self.decisions:
            raise AssertionError(
                "Mock Tool Loop 没有预设后续决策"
            )

        # 每次决策都应该能看到此前的工具调用历史。
        assert len(tool_history) >= 1

        return self.decisions.pop(0)


# ============================================================
# 3. Mock LLM
# ============================================================

class MockLLMClient:
    """
    记录最终 Prompt，不调用真实模型。
    """

    def __init__(self):
        self.messages = None

    async def chat(
        self,
        messages,
        temperature,
        max_tokens,
    ):
        self.messages = messages

        return SimpleNamespace(
            content="这是模拟生成的最终回答。",
            model="mock-model",
            prompt_tokens=100,
            completion_tokens=30,
            total_tokens=130,
            finish_reason="stop",
        )


# ============================================================
# 4. 构造工具执行结果
# ============================================================

def build_failure_result(error):
    return {
        "tool_name": "mock_tool",
        "tool_id": "mock-tool-id",
        "provider_type": "mcp",
        "success": False,
        "result": {
            "is_error": True,
            "content": [
                {
                    "type": "text",
                    "text": error,
                }
            ],
        },
        "normalized_result": {
            "success": False,
            "data": None,
            "text": error,
            "is_error": True,
        },
    }


def build_success_result(data):
    return {
        "tool_name": "mock_tool",
        "tool_id": "mock-tool-id",
        "provider_type": "mcp",
        "success": True,
        "result": data,
        "normalized_result": {
            "success": True,
            "data": data,
            "text": "",
            "is_error": False,
        },
    }


# ============================================================
# 5. 执行完整链路
# ============================================================

async def execute_failure_flow(
    dispatcher_results,
    decisions,
):
    """
    执行：

    Tool Loop
        |
        v
    保存 Step 输出
        |
        v
    LLMGenerationHandler
        |
        v
    Mock LLM
    """

    context = ExecutionContext(
        user_input="查询指定地区最近一个月的业务数据"
    )

    tool_step = ExecutionStep(
        step_type=StepType.TOOL_CALL,
        name="initial_tool_call",
        description="首次工具调用",
        input_data={
            "query": "查询业务数据",
            "arguments": {},
            "required_capabilities": [],
        },
    )

    dispatcher = MockDispatcher(
        dispatcher_results
    )

    tool_loop = MockDecisionToolLoop(
        dispatcher=dispatcher,
        decisions=decisions,
    )

    # 1. 执行 Tool Loop。
    loop_result = await tool_loop.handle(
        tool_step,
        context,
    )

    # 2. 保存 Tool Loop 输出。
    context.set_step_output(
        tool_step.step_id,
        loop_result,
    )

    # 3. 构造最终 LLM Generation Step。
    llm_step = ExecutionStep(
        step_type=StepType.LLM_GENERATION,
        name="final_answer",
        description="生成最终回答",
        depends_on=[
            tool_step.step_id,
        ],
    )

    mock_llm = MockLLMClient()

    handler = LLMGenerationHandler(
        llm_client=mock_llm,
    )

    # 4. 执行最终回答生成。
    final_result = await handler.handle(
        llm_step,
        context,
    )

    return {
        "loop_result": loop_result,
        "final_result": final_result,
        "mock_llm": mock_llm,
        "dispatcher": dispatcher,
    }


# ============================================================
# 6. 测试：首次失败，替代工具成功
# ============================================================

async def test_fallback_tool_success():
    print("\n========== TEST 1: FALLBACK SUCCESS ==========")

    result = await execute_failure_flow(
        dispatcher_results=[
            build_failure_result(
                "首次查询工具暂时不可用"
            ),
            build_success_result({
                "region": "重庆",
                "total_sales": 1258000,
                "currency": "CNY",
            }),
        ],
        decisions=[
            {
                "action": "call_tool",
                "tool_query": "使用其他工具查询业务数据",
                "arguments": {},
                "required_capabilities": [],
            },
            {
                "action": "final",
            },
        ],
    )

    loop_result = result["loop_result"]
    final_result = result["final_result"]
    mock_llm = result["mock_llm"]

    # Tool Loop 记录两次调用。
    assert loop_result["tool_call_count"] == 2

    # 第一次失败，第二次成功。
    assert loop_result["tool_calls"][0]["success"] is False
    assert loop_result["tool_calls"][1]["success"] is True

    assert loop_result["has_tool_errors"] is True
    assert loop_result["failed_tool_calls"] == 1
    assert loop_result["successful_tool_calls"] == 1

    # Dispatcher 确实执行了两次。
    assert result["dispatcher"].call_count == 2

    # LLM Generation 正确统计执行状态。
    assert final_result["tool_status"] == {
        "successful_tool_calls": 1,
        "failed_tool_calls": 1,
        "has_tool_errors": True,
    }

    # Prompt 中保留成功数据和失败信息。
    user_prompt = mock_llm.messages[1]["content"]

    assert "1258000" in user_prompt
    assert "首次查询工具暂时不可用" in user_prompt

    # System Prompt 包含成功与失败隔离规则。
    system_prompt = mock_llm.messages[0]["content"]

    assert "错误文本不是业务数据" in system_prompt
    assert "只能使用成功调用提供的有效数据" in system_prompt

    print("[PASS] 首次工具调用失败")
    print("[PASS] 替代工具调用成功")
    print("[PASS] Tool Loop 保留两次调用记录")
    print("[PASS] LLM 正确统计成功与失败次数")
    print("[PASS] LLM Prompt 同时保留有效数据和错误信息")
    print("[PASS] LLM Prompt 包含失败数据隔离规则")


# ============================================================
# 7. 测试：所有工具调用均失败
# ============================================================

async def test_all_tools_failed():
    print("\n========== TEST 2: ALL TOOLS FAILED ==========")

    result = await execute_failure_flow(
        dispatcher_results=[
            build_failure_result(
                "第一次工具调用失败"
            ),
            build_failure_result(
                "替代工具调用也失败"
            ),
        ],
        decisions=[
            {
                "action": "call_tool",
                "tool_query": "尝试其他方式查询业务数据",
                "arguments": {},
                "required_capabilities": [],
            },
            {
                "action": "final",
            },
        ],
    )

    loop_result = result["loop_result"]
    final_result = result["final_result"]
    mock_llm = result["mock_llm"]

    # 所有工具调用都失败。
    assert loop_result["tool_call_count"] == 2
    assert loop_result["success"] is False
    assert loop_result["has_tool_errors"] is True

    assert loop_result["failed_tool_calls"] == 2
    assert loop_result["successful_tool_calls"] == 0

    # LLM 正确识别没有任何成功工具调用。
    assert final_result["tool_status"] == {
        "successful_tool_calls": 0,
        "failed_tool_calls": 2,
        "has_tool_errors": True,
    }

    user_prompt = mock_llm.messages[1]["content"]
    system_prompt = mock_llm.messages[0]["content"]

    assert "第一次工具调用失败" in user_prompt
    assert "替代工具调用也失败" in user_prompt

    assert "所有相关工具调用均失败" in system_prompt
    assert "不得根据经验猜测" in system_prompt

    print("[PASS] 两次工具调用均失败")
    print("[PASS] Tool Loop 正确统计失败次数")
    print("[PASS] LLM 识别没有有效工具数据")
    print("[PASS] LLM Prompt 要求明确告知用户无法获取数据")
    print("[PASS] LLM Prompt 禁止猜测业务结果")


# ============================================================
# 8. 主测试入口
# ============================================================

async def main():
    await test_fallback_tool_success()
    await test_all_tools_failed()

    print("\n========================================")
    print("AGENT TOOL FAILURE FLOW")
    print("ALL TESTS PASSED")
    print("========================================")


if __name__ == "__main__":
    asyncio.run(main())
