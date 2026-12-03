
"""
Agent MCP Auto Execution Integration Test

完整验证：

ExecutionEngine
    -> ToolDispatcher
        -> ToolDiscoveryService
            -> Vector + Keyword Search
        -> MCPToolAdapter
            -> ToolCatalog
        -> MCP Provider
            -> Remote MCP Server

本测试不直接指定 tool_id 或 tool_name，
必须通过自然语言自动发现 paperSearch。
"""

import asyncio
import json
import uuid

from app.main import app
from app.db.session import AsyncSessionLocal

from app.embedding.spaces.service import EmbeddingSpaceService

from app.executor import (
    execution_engine,
    executor_registry,
)

from app.planner.schemas import (
    ExecutionPlan,
    ExecutionStep,
    PlanStatus,
    StepStatus,
    StepType,
)

from app.tools import (
    ToolDispatcher,
    ToolRegistry,
)

from app.tools.catalog.runtime import create_tool_runtime


# 预期发现的工具，仅用于测试结果断言。
# 不会传给 Dispatcher 参与工具发现。
EXPECTED_TOOL_ID = (
    "15c65ef9-3192-450b-87f4-dbc4e3fc2dc6"
)

EXPECTED_REMOTE_TOOL_NAME = "paperSearch"


async def main():

    print("\n========== AGENT MCP AUTO EXECUTION TEST ==========")

    # 使用 FastAPI 正式生命周期初始化 Embedding 等组件。
    async with app.router.lifespan_context(app):

        embedding_space_service: EmbeddingSpaceService = (
            app.state.embedding_space_service
        )

        # 创建本次测试专用的 Tool Registry。
        runtime_registry = ToolRegistry()

        # 创建请求级 Tool Runtime。
        async with AsyncSessionLocal() as session:

            runtime = create_tool_runtime(
                session=session,
                embedding_space_service=embedding_space_service,
                tool_registry=runtime_registry,
            )

            # 创建 Dispatcher。
            # 内置工具仍使用全局 Registry，
            # MCP 工具使用 context 注入的 Runtime Registry。
            dispatcher = ToolDispatcher(
                registry=ToolRegistry()
            )

            # 注册 TOOL_CALL Handler。
            executor_registry.register(
                StepType.TOOL_CALL,
                dispatcher.handle_step,
            )

            # ------------------------------------------------
            # 1. 构造自然语言任务
            # ------------------------------------------------

            user_input = (
                "帮我检索人工智能 Agent 技术在企业业务流程"
                "自动化中的应用研究，返回相关学术论文。"
            )

            step = ExecutionStep(
                step_id=str(uuid.uuid4()),
                step_type=StepType.TOOL_CALL,
                name="automatic_mcp_discovery",
                description=user_input,
                input_data={
                    # 故意不传 tool_id。
                    # 故意不传 tool_name。
                    # Dispatcher 必须自己发现工具。
                    "query": user_input,
                    "arguments": {
                        "message": (
                            "人工智能 Agent 技术在企业业务流程"
                            "自动化中的应用研究"
                        ),
                        "page": 1,
                        "size": 5,
                    },
                },
                required_capabilities=[],
                status=StepStatus.PENDING,
            )

            plan = ExecutionPlan(
                plan_id=str(uuid.uuid4()),
                intent_name="academic_paper_search",
                execution_mode="tool",
                description="MCP 自动发现与执行集成测试",
                status=PlanStatus.CREATED,
                steps=[step],
                need_clarification=False,
            )

            # ------------------------------------------------
            # 2. 执行完整 Agent 工具调用链
            # ------------------------------------------------

            print("\n[1] 用户任务：")
            print(user_input)

            print("\n[2] 开始执行 Agent ExecutionEngine...")

            result = await execution_engine.execute(
                plan=plan,
                user_input=user_input,
                shared_data={
                    ToolDispatcher.RUNTIME_CONTEXT_KEY: runtime,
                },
            )

            # ------------------------------------------------
            # 3. 输出执行结果
            # ------------------------------------------------

            print("\n[3] ExecutionPlan 状态：")
            print(result.status)

            executed_step = result.steps[0]

            print("\n[4] Step 状态：")
            print(executed_step.status)

            print("\n[5] Step 输出：")

            print(
                json.dumps(
                    executed_step.output_data,
                    ensure_ascii=False,
                    indent=2,
                    default=str,
                )
            )

            # ------------------------------------------------
            # 4. 验证自动发现和执行结果
            # ------------------------------------------------

            if result.status != PlanStatus.COMPLETED:
                raise RuntimeError(
                    "ExecutionPlan 执行失败："
                    f"{executed_step.output_data}"
                )

            if executed_step.status != StepStatus.SUCCESS:
                raise RuntimeError(
                    "TOOL_CALL Step 执行失败："
                    f"{executed_step.output_data}"
                )

            output = executed_step.output_data

            assert output["success"] is True

            assert (
                output["provider_type"] == "mcp"
            ), (
                "自动发现结果不是 MCP 工具："
                f"{output}"
            )

            assert (
                str(output["tool_id"]) == EXPECTED_TOOL_ID
            ), (
                "发现的 MCP tool_id 与预期不一致："
                f"{output.get('tool_id')}"
            )

            assert (
                output["tool_name"] == EXPECTED_REMOTE_TOOL_NAME
            ), (
                "远端工具名称不正确："
                f"{output.get('tool_name')}"
            )

            assert isinstance(output["result"], dict)

            assert output["result"].get("success") is True

            print("\n[PASS] ExecutionEngine 调度成功")
            print("[PASS] ToolDispatcher 自动发现 MCP 工具")
            print("[PASS] ToolDiscoveryService 检索成功")
            print("[PASS] MCPToolAdapter 动态加载成功")
            print("[PASS] MCP Provider 远程调用成功")
            print("[PASS] MCP tool_id 身份校验成功")
            print("[PASS] 工具返回结果校验成功")

    print("\n========== ALL TESTS PASSED ==========")


if __name__ == "__main__":
    asyncio.run(main())
