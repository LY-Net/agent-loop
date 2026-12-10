
import asyncio
from types import SimpleNamespace

from app.executor.tool_loop import ToolLoopHandler


class MockDispatcher:

    async def dispatch(self, step, context):
        return {
            "tool_name": "mock_tool",
            "tool_id": "mock-id",
            "provider_type": "mcp",
            "success": False,
            "result": {
                "is_error": True,
                "content": [{"type": "text", "text": "模拟工具错误"}],
            },
            "normalized_result": {
                "success": False,
                "data": None,
                "text": "模拟工具错误",
                "is_error": True,
            },
        }


class MockToolLoop(ToolLoopHandler):

    async def _decide_next_action(
        self,
        user_input,
        tool_history,
        knowledge_context=None,
    ):
        # 验证 LLM 决策器收到的历史包含失败状态。
        assert tool_history[0]["success"] is False
        assert "模拟工具错误" in tool_history[0]["error"]

        return {"action": "final"}


async def main():

    handler = MockToolLoop(
        dispatcher=MockDispatcher(),
        max_tool_calls=5,
    )

    step = SimpleNamespace(
        input_data={
            "query": "模拟工具调用",
            "arguments": {},
            "required_capabilities": [],
        },
    )

    context = SimpleNamespace(
        user_input="测试工具失败结果",
    )

    result = await handler.handle(step, context)

    assert result["success"] is False
    assert result["has_tool_errors"] is True
    assert result["failed_tool_calls"] == 1
    assert result["successful_tool_calls"] == 0

    print("[PASS] 工具失败状态进入 Tool History")
    print("[PASS] 错误信息传递给 LLM 决策器")
    print("[PASS] Tool Loop 正确统计失败调用")
    print("[PASS] Tool Loop 不再错误报告全部成功")

    print("\n========== ALL TESTS PASSED ==========")


if __name__ == "__main__":
    asyncio.run(main())
