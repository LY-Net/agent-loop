
"""
MCP Tool Execution Integration Test

通过真实 Tool Runtime 加载 MCP 工具，
验证动态参数模型和远程 MCP 调用。
"""

import asyncio
import json

from app.main import app
from app.db.session import AsyncSessionLocal
from app.tools.catalog.runtime import create_tool_runtime
from app.tools.registry import ToolRegistry


TOOL_ID = "15c65ef9-3192-450b-87f4-dbc4e3fc2dc6"


async def main():

    print("\n========== MCP TOOL EXECUTION TEST ==========")

    # 使用应用正式生命周期初始化基础设施
    async with app.router.lifespan_context(app):

        embedding_space_service = (
            app.state.embedding_space_service
        )

        registry = ToolRegistry()

        async with AsyncSessionLocal() as session:

            # 创建请求级 Tool Runtime
            runtime = create_tool_runtime(
                session=session,
                embedding_space_service=embedding_space_service,
                tool_registry=registry,
            )

            # 1. 从 Catalog 动态加载工具
            definition = await runtime.adapter.load_tool(
                TOOL_ID
            )

            print(
                f"\n[1] 工具加载成功: {definition.name}"
            )

            # 2. 构建并验证参数
            arguments = {
                "message": (
                    "人工智能 Agent 技术在企业业务流程"
                    "自动化中的应用研究"
                ),
                "page": 1,
                "size": 5,
            }

            validated_input = definition.input_model(
                **arguments
            )

            print("\n[2] 参数验证成功")
            print(validated_input.model_dump())

            # 3. 调用通用 MCP Handler
            print("\n[3] 开始调用远端 MCP Server...")

            result = await definition.handler(
                input_data=validated_input,
                context=None,
            )

            # 4. 输出执行结果
            print("\n[4] MCP 执行结果")

            print(
                json.dumps(
                    result,
                    ensure_ascii=False,
                    indent=2,
                    default=str,
                )
            )

            # 5. 判断调用结果
            if not isinstance(result, dict):
                raise TypeError(
                    f"MCP 返回结果类型错误: {type(result)}"
                )

            if not result.get("success"):
                raise RuntimeError(
                    f"MCP 工具执行失败: {result}"
                )

    print("\n========== MCP EXECUTION PASSED ==========")


if __name__ == "__main__":
    asyncio.run(main())
