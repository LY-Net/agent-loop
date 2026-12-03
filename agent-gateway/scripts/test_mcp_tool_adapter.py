
"""
MCP Tool Adapter Integration Test

使用 FastAPI 应用的真实生命周期初始化：
1. Embedding Provider
2. Embedding Space Registry
3. Embedding Space Service
4. 数据库 Session
5. Tool Runtime

验证 MCP 工具能否从 Catalog 动态加载，
并生成正确的 Pydantic 参数模型。
"""

import asyncio

from app.main import app
from app.db.session import AsyncSessionLocal
from app.tools.catalog.runtime import create_tool_runtime
from app.tools.registry import ToolRegistry


TOOL_ID = "15c65ef9-3192-450b-87f4-dbc4e3fc2dc6"


async def main():

    print("\n========== MCP ADAPTER TEST ==========")

    # 使用应用正式生命周期初始化 Embedding 等基础组件
    async with app.router.lifespan_context(app):

        embedding_space_service = (
            app.state.embedding_space_service
        )

        # 创建独立的运行时 Registry
        registry = ToolRegistry()

        # 创建数据库 Session
        async with AsyncSessionLocal() as session:

            # 创建请求级 Tool Runtime
            runtime = create_tool_runtime(
                session=session,
                embedding_space_service=embedding_space_service,
                tool_registry=registry,
            )

            # 1. 动态加载 MCP 工具
            definition = await runtime.adapter.load_tool(
                TOOL_ID
            )

            print("\n[1] 工具动态加载成功")
            print("Gateway Name:", definition.name)
            print("Description:", definition.description)

            # 2. 检查动态生成的参数模型
            print("\n[2] 动态参数模型")
            print(
                definition.input_model.model_json_schema()
            )

            # 3. 检查运行时注册结果
            registered = runtime.registry.get(
                definition.name
            )

            assert registered is definition

            print("\n[3] 工具注册成功")
            print("Tool Name:", definition.name)

            # 4. 验证参数
            validated = definition.input_model(
                message="人工智能 Agent 技术研究",
                page=1,
                size=10,
            )

            print("\n[4] 参数验证成功")
            print(validated.model_dump())

    print("\n========== ALL TESTS PASSED ==========")


if __name__ == "__main__":
    asyncio.run(main())
