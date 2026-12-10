
"""
Tool Loop Resilience 测试。

覆盖：
1. Dispatcher 抛出异常后，Tool Loop 可以继续调用备用工具。
2. 后续工具可以引用前序工具的结果。
3. 支持嵌套字典和数组索引引用。
4. 拒绝引用失败调用。
5. 拒绝未来调用和非法索引。
6. 拒绝不存在的字段和非法路径。
"""

import asyncio
from types import SimpleNamespace

from app.executor.context import ExecutionContext
from app.executor.tool_loop import ToolLoopHandler
from app.planner.schemas import ExecutionStep, StepType


# ============================================================
# 1. Mock Dispatcher
# ============================================================

class MockDispatcher:

    def __init__(self, results):
        self.results = list(results)
        self.call_count = 0
        self.received_steps = []

    async def dispatch(self, step, context):
        self.received_steps.append(step)

        index = self.call_count
        self.call_count += 1

        if index >= len(self.results):
            raise AssertionError(
                "MockDispatcher 没有预设更多结果"
            )

        result = self.results[index]

        if isinstance(result, Exception):
            raise result

        return result


# ============================================================
# 2. Mock Tool Loop
# ============================================================

class MockDecisionToolLoop(ToolLoopHandler):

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
                "没有预设下一步决策"
            )

        return self.decisions.pop(0)


# ============================================================
# 3. 测试数据
# ============================================================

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


def build_failure_result(error):
    return {
        "tool_name": "mock_tool",
        "tool_id": "mock-tool-id",
        "provider_type": "mcp",
        "success": False,
        "result": {
            "error": error,
        },
        "normalized_result": {
            "success": False,
            "data": None,
            "text": error,
            "is_error": True,
        },
    }


def build_initial_step():
    return ExecutionStep(
        step_type=StepType.TOOL_CALL,
        name="initial_tool",
        description="首次工具调用",
        input_data={
            "query": "查询初始数据",
            "arguments": {},
            "required_capabilities": [],
        },
    )


def build_context():
    return ExecutionContext(
        user_input="查询指定地区的会议数据"
    )


# ============================================================
# 4. 测试：Dispatcher 异常后继续执行
# ============================================================

async def test_dispatch_exception_fallback():

    print("\n========== TEST 1: EXCEPTION FALLBACK ==========")

    dispatcher = MockDispatcher([
        RuntimeError("首次工具执行发生异常"),
        build_success_result({
            "meeting_count": 12,
        }),
    ])

    loop = MockDecisionToolLoop(
        dispatcher=dispatcher,
        decisions=[
            {
                "action": "call_tool",
                "tool_query": "使用备用工具查询会议数量",
                "arguments": {},
                "required_capabilities": [],
            },
            {
                "action": "final",
            },
        ],
    )

    result = await loop.handle(
        build_initial_step(),
        build_context(),
    )

    assert dispatcher.call_count == 2

    assert result["tool_call_count"] == 2
    assert result["failed_tool_calls"] == 1
    assert result["successful_tool_calls"] == 1

    assert result["tool_calls"][0]["success"] is False
    assert result["tool_calls"][1]["success"] is True

    assert "首次工具执行发生异常" in result["tool_calls"][0]["error"]

    print("[PASS] Dispatcher 异常被捕获")
    print("[PASS] 异常转换为统一失败记录")
    print("[PASS] Tool Loop 继续执行备用工具")
    print("[PASS] 备用工具成功")
    print("[PASS] 两次调用均被保留")


# ============================================================
# 5. 测试：嵌套结果引用
# ============================================================

def test_nested_reference_resolution():

    print("\n========== TEST 2: NESTED REFERENCES ==========")

    history = [
        {
            "index": 1,
            "success": True,
            "output": {
                "success": True,
                "data": {
                    "city_slug": "salt-lake-county-ut",
                    "meta": {
                        "ids": [10, 20],
                    },
                },
            },
        }
    ]

    arguments = {
        "city_slug": {
            "$tool_result": {
                "call_index": 1,
                "path": ["data", "city_slug"],
            }
        },
        "nested": {
            "ids": [
                {
                    "$tool_result": {
                        "call_index": 1,
                        "path": [
                            "data",
                            "meta",
                            "ids",
                            1,
                        ],
                    }
                }
            ]
        },
    }

    resolved = ToolLoopHandler._resolve_argument_references(
        arguments,
        history,
    )

    assert resolved == {
        "city_slug": "salt-lake-county-ut",
        "nested": {
            "ids": [20],
        },
    }

    print("[PASS] 字典字段引用")
    print("[PASS] 多级嵌套字段引用")
    print("[PASS] 数组索引引用")
    print("[PASS] 嵌套参数递归解析")


# ============================================================
# 6. 测试：实际 Tool Loop 传递解析后的参数
# ============================================================

async def test_reference_in_real_loop():

    print("\n========== TEST 3: REFERENCE IN LOOP ==========")

    dispatcher = MockDispatcher([
        build_success_result({
            "city_slug": "salt-lake-county-ut",
        }),
        build_success_result({
            "meeting_count": 8,
        }),
    ])

    loop = MockDecisionToolLoop(
        dispatcher=dispatcher,
        decisions=[
            {
                "action": "call_tool",
                "tool_query": "查询该地区的会议",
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
            },
        ],
    )

    result = await loop.handle(
        build_initial_step(),
        build_context(),
    )

    assert result["tool_call_count"] == 2
    assert result["failed_tool_calls"] == 0

    second_step = dispatcher.received_steps[1]

    actual_arguments = second_step.input_data["arguments"]

    assert actual_arguments == {
        "city_slug": "salt-lake-county-ut",
    }

    assert "$tool_result" not in actual_arguments

    print("[PASS] Tool Loop 正确解析结果引用")
    print("[PASS] Dispatcher 收到真实参数值")
    print("[PASS] 引用标记不会传入实际工具")
    print("[PASS] 两次工具调用全部成功")


# ============================================================
# 7. 测试：拒绝非法引用
# ============================================================

def test_invalid_references():

    print("\n========== TEST 4: INVALID REFERENCES ==========")

    history = [
        {
            "index": 1,
            "success": False,
            "output": {
                "data": None,
            },
        },
        {
            "index": 2,
            "success": True,
            "output": {
                "data": {
                    "city_slug": "salt-lake-county-ut",
                    "ids": [10, 20],
                },
            },
        },
    ]

    invalid_references = [
        (
            "引用失败调用",
            {
                "$tool_result": {
                    "call_index": 1,
                    "path": ["data"],
                }
            },
        ),
        (
            "引用未来调用",
            {
                "$tool_result": {
                    "call_index": 3,
                    "path": ["data"],
                }
            },
        ),
        (
            "引用零号调用",
            {
                "$tool_result": {
                    "call_index": 0,
                    "path": [],
                }
            },
        ),
        (
            "布尔值调用索引",
            {
                "$tool_result": {
                    "call_index": True,
                    "path": [],
                }
            },
        ),
        (
            "不存在的字段",
            {
                "$tool_result": {
                    "call_index": 2,
                    "path": ["data", "missing"],
                }
            },
        ),
        (
            "数组索引越界",
            {
                "$tool_result": {
                    "call_index": 2,
                    "path": ["data", "ids", 10],
                }
            },
        ),
        (
            "字典字段类型错误",
            {
                "$tool_result": {
                    "call_index": 2,
                    "path": ["data", 0],
                }
            },
        ),
        (
            "数组索引类型错误",
            {
                "$tool_result": {
                    "call_index": 2,
                    "path": ["data", "ids", "0"],
                }
            },
        ),
        (
            "path 类型错误",
            {
                "$tool_result": {
                    "call_index": 2,
                    "path": "data",
                }
            },
        ),
        (
            "引用结构包含额外字段",
            {
                "$tool_result": {
                    "call_index": 2,
                    "path": [],
                    "extra": True,
                }
            },
        ),
    ]

    for name, reference in invalid_references:

        try:
            ToolLoopHandler._resolve_argument_references(
                reference,
                history,
            )
        except ValueError:
            print(f"[PASS] {name}")
        else:
            raise AssertionError(
                f"非法引用没有被拒绝：{name}"
            )


# ============================================================
# 8. 主测试入口
# ============================================================

async def main():

    await test_dispatch_exception_fallback()

    test_nested_reference_resolution()

    await test_reference_in_real_loop()

    test_invalid_references()

    print("\n========================================")
    print("TOOL LOOP RESILIENCE")
    print("ALL TESTS PASSED")
    print("========================================")


if __name__ == "__main__":
    asyncio.run(main())
