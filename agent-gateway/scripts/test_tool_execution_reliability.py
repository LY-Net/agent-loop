"""
工具执行可靠性回归测试。

覆盖：
1. 只读/幂等工具的瞬时错误有限重试。
2. 破坏性或未声明安全的工具禁止自动重试。
3. 单工具超时、调用方取消、结果大小和异常返回保护。
4. 参数校验失败不会进入 Handler 或重试。
5. Agent 总体执行预算与取消状态收敛。

本测试不连接数据库、真实 MCP 或真实 LLM。
"""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

from pydantic import BaseModel, ValidationError

from app.core.config import settings
from app.executor.context import ExecutionContext
from app.executor.executor import ExecutionEngine
from app.executor.registry import ExecutorRegistry
from app.planner.schemas import (
    ExecutionPlan,
    ExecutionStep,
    PlanStatus,
    StepStatus,
    StepType,
)
from app.tools.dispatcher import (
    ToolDispatcher,
    ToolExecutionTimeoutError,
    ToolResultTooLargeError,
)
from app.tools.registry import ToolRegistry
from app.tools.schemas import ToolDefinition


class QueryInput(BaseModel):
    value: str


def build_context() -> ExecutionContext:
    return ExecutionContext(
        user_input="执行可靠性测试",
        plan_id="reliability-test-plan",
    )


def build_step(arguments=None) -> ExecutionStep:
    return ExecutionStep(
        step_type=StepType.TOOL_CALL,
        name="reliability_tool_step",
        input_data={
            "tool_name": "reliability_tool",
            "query": "执行可靠性测试",
            "arguments": arguments or {"value": "ok"},
        },
    )


def build_dispatcher(handler, metadata=None) -> ToolDispatcher:
    registry = ToolRegistry()
    registry.register(ToolDefinition(
        name="reliability_tool",
        description="可靠性测试工具",
        input_model=QueryInput,
        handler=handler,
        metadata={
            "provider_type": "builtin",
            **(metadata or {}),
        },
    ))
    return ToolDispatcher(registry=registry)


async def test_retry_safe_transient_failure():
    calls = 0

    async def handler(arguments, context):
        nonlocal calls
        calls += 1

        if calls == 1:
            raise ConnectionError("模拟瞬时连接失败")

        return {"value": arguments.value}

    dispatcher = build_dispatcher(
        handler,
        metadata={
            "retry_safe": True,
            "execution_policy": {
                "max_retries": 1,
                "retry_backoff_seconds": 0,
            },
        },
    )
    result = await dispatcher.dispatch(build_step(), build_context())

    assert calls == 2
    assert result["success"] is True
    assert result["attempt_count"] == 2
    assert result["retried"] is True

    grouped_error = RuntimeError("MCP TaskGroup 失败")
    grouped_error.__cause__ = ExceptionGroup(
        "transport errors",
        [ConnectionError("连接关闭")],
    )
    assert ToolDispatcher._is_retryable_error(grouped_error) is True


async def test_destructive_tool_never_retries():
    calls = 0

    async def handler(arguments, context):
        nonlocal calls
        calls += 1
        raise ConnectionError("破坏性工具模拟连接失败")

    dispatcher = build_dispatcher(
        handler,
        metadata={
            "retry_safe": True,
            "annotations": {
                "readOnlyHint": False,
                "destructiveHint": True,
                "idempotentHint": True,
            },
            "execution_policy": {
                "max_retries": 1,
                "retry_backoff_seconds": 0,
            },
        },
    )

    try:
        await dispatcher.dispatch(build_step(), build_context())
        raise AssertionError("破坏性工具异常后不应执行成功")
    except ConnectionError as exc:
        assert getattr(exc, "attempt_count", None) == 1

    assert calls == 1


async def test_tool_timeout_and_retry_limit():
    calls = 0

    async def handler(arguments, context):
        nonlocal calls
        calls += 1
        await asyncio.sleep(0.1)
        return {"unexpected": True}

    dispatcher = build_dispatcher(
        handler,
        metadata={
            "annotations": {
                "readOnlyHint": True,
                "destructiveHint": False,
            },
            "execution_policy": {
                "timeout_seconds": 0.01,
                # 请求策略不能突破全局 TOOL_MAX_RETRIES 上限。
                "max_retries": settings.TOOL_MAX_RETRIES + 5,
                "retry_backoff_seconds": 0,
            },
        },
    )

    try:
        await dispatcher.dispatch(build_step(), build_context())
        raise AssertionError("超时工具不应执行成功")
    except ToolExecutionTimeoutError as exc:
        assert getattr(exc, "attempt_count", None) == (
            settings.TOOL_MAX_RETRIES + 1
        )

    assert calls == settings.TOOL_MAX_RETRIES + 1


async def test_result_and_validation_guards():
    oversized_calls = 0

    async def oversized_handler(arguments, context):
        nonlocal oversized_calls
        oversized_calls += 1
        return {"content": "x" * 1000}

    oversized_dispatcher = build_dispatcher(
        oversized_handler,
        metadata={
            "retry_safe": True,
            "execution_policy": {
                "max_result_bytes": 200,
                "max_retries": 1,
                "retry_backoff_seconds": 0,
            },
        },
    )

    try:
        await oversized_dispatcher.dispatch(
            build_step(),
            build_context(),
        )
        raise AssertionError("超大工具结果应被拒绝")
    except ToolResultTooLargeError:
        pass

    assert oversized_calls == 1

    malformed_calls = 0

    async def malformed_handler(arguments, context):
        nonlocal malformed_calls
        malformed_calls += 1
        return ["not", "a", "dict"]

    malformed_dispatcher = build_dispatcher(
        malformed_handler,
        metadata={
            "retry_safe": True,
            "execution_policy": {
                "max_retries": 1,
                "retry_backoff_seconds": 0,
            },
        },
    )

    try:
        await malformed_dispatcher.dispatch(
            build_step(),
            build_context(),
        )
        raise AssertionError("异常返回类型应被拒绝")
    except TypeError:
        pass

    assert malformed_calls == 1

    validation_calls = 0

    async def validation_handler(arguments, context):
        nonlocal validation_calls
        validation_calls += 1
        return {"unexpected": True}

    validation_dispatcher = build_dispatcher(validation_handler)

    try:
        await validation_dispatcher.dispatch(
            build_step({"unexpected": "field"}),
            build_context(),
        )
        raise AssertionError("非法参数应在 Handler 前被拒绝")
    except ValidationError:
        pass

    assert validation_calls == 0


async def test_dispatch_cancellation_propagates():
    started = asyncio.Event()

    async def handler(arguments, context):
        started.set()
        await asyncio.sleep(10)
        return {"unexpected": True}

    dispatcher = build_dispatcher(handler)
    task = asyncio.create_task(
        dispatcher.dispatch(build_step(), build_context())
    )

    await asyncio.wait_for(started.wait(), timeout=1)
    task.cancel()

    try:
        await task
        raise AssertionError("取消后的工具任务不应返回结果")
    except asyncio.CancelledError:
        pass


async def test_mcp_transport_error_updates_server_state():
    calls = 0

    async def handler(arguments, context):
        nonlocal calls
        calls += 1
        raise ConnectionError("模拟 MCP Server 断开")

    dispatcher = build_dispatcher(
        handler,
        metadata={
            "provider_type": "mcp",
            "server_id": "server-reliability-test",
            "annotations": {
                "readOnlyHint": True,
                "destructiveHint": False,
            },
            "execution_policy": {
                "max_retries": 1,
                "retry_backoff_seconds": 0,
            },
        },
    )
    marker = AsyncMock(return_value=True)
    context = build_context()
    context.shared_data[ToolDispatcher.RUNTIME_CONTEXT_KEY] = (
        SimpleNamespace(
            catalog_service=SimpleNamespace(
                mark_server_execution_error=marker,
            )
        )
    )

    try:
        await dispatcher.dispatch(build_step(), context)
        raise AssertionError("MCP 连接失败不应返回成功")
    except ConnectionError:
        pass

    assert calls == 2
    marker.assert_awaited_once_with("server-reliability-test")


def build_slow_plan() -> ExecutionPlan:
    first_step = ExecutionStep(
        step_type=StepType.TOOL_CALL,
        name="slow_step",
    )
    second_step = ExecutionStep(
        step_type=StepType.LLM_GENERATION,
        name="never_started_step",
        depends_on=[first_step.step_id],
    )
    return ExecutionPlan(
        intent_name="reliability_timeout",
        execution_mode="tool",
        steps=[first_step, second_step],
    )


async def test_agent_timeout_and_cancellation_state():
    started = asyncio.Event()

    async def slow_handler(step, context):
        started.set()
        await asyncio.sleep(10)
        return {"unexpected": True}

    registry = ExecutorRegistry()
    registry.register(StepType.TOOL_CALL, slow_handler)
    registry.register(StepType.LLM_GENERATION, slow_handler)
    engine = ExecutionEngine(registry=registry)

    timeout_plan = build_slow_plan()
    timed_out = await engine.execute(
        plan=timeout_plan,
        user_input="测试总体执行超时",
        shared_data={
            ExecutionEngine.EXECUTION_TIMEOUT_CONTEXT_KEY: 0.01,
        },
    )

    assert timed_out.status == PlanStatus.FAILED
    assert timed_out.steps[0].status == StepStatus.FAILED
    assert timed_out.steps[0].output_data["error_type"] == (
        "AgentExecutionTimeoutError"
    )
    assert timed_out.steps[1].status == StepStatus.SKIPPED

    started.clear()
    cancelled_plan = build_slow_plan()
    task = asyncio.create_task(engine.execute(
        plan=cancelled_plan,
        user_input="测试调用方取消",
    ))
    await asyncio.wait_for(started.wait(), timeout=1)
    task.cancel()

    try:
        await task
        raise AssertionError("取消后的 Agent 任务不应返回结果")
    except asyncio.CancelledError:
        pass

    assert cancelled_plan.status == PlanStatus.FAILED
    assert cancelled_plan.steps[0].status == StepStatus.FAILED
    assert cancelled_plan.steps[0].output_data["error_type"] == (
        "AgentExecutionCancelledError"
    )
    assert cancelled_plan.steps[1].status == StepStatus.SKIPPED


async def main():
    await test_retry_safe_transient_failure()
    print("[PASS] 只读/幂等工具瞬时错误有限重试")

    await test_destructive_tool_never_retries()
    print("[PASS] 破坏性工具禁止自动重试")

    await test_tool_timeout_and_retry_limit()
    print("[PASS] 单工具超时与重试次数上限")

    await test_result_and_validation_guards()
    print("[PASS] 参数、返回类型和结果大小保护")

    await test_dispatch_cancellation_propagates()
    print("[PASS] 工具调用取消向上传播")

    await test_mcp_transport_error_updates_server_state()
    print("[PASS] MCP 传输失败耗尽重试后更新 Server 状态")

    await test_agent_timeout_and_cancellation_state()
    print("[PASS] Agent 总预算与取消状态收敛")

    print("\nTOOL EXECUTION RELIABILITY: ALL TESTS PASSED")


if __name__ == "__main__":
    asyncio.run(main())
