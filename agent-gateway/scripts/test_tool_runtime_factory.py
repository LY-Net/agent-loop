
"""
Tool Runtime Factory Test

验证：
1. Runtime 可以正常创建。
2. Catalog 和 Discovery 共享同一个 Session。
3. Adapter 使用当前 CatalogService。
4. Registry 由外部注入。
5. 不触发真实数据库和 MCP 网络请求。
"""

import unittest
from unittest.mock import Mock

from sqlalchemy.ext.asyncio import AsyncSession

from app.embedding.spaces.service import EmbeddingSpaceService

from app.tools.catalog.runtime import create_tool_runtime
from app.tools.catalog.service import ToolCatalogService

from app.tools.discovery.service import ToolDiscoveryService

from app.tools.catalog.adapter import MCPToolAdapter
from app.tools.registry import ToolRegistry


class ToolRuntimeFactoryTest(unittest.TestCase):

    def test_create_tool_runtime(self):
        # 模拟请求级 Session
        session = Mock(spec=AsyncSession)

        # 模拟应用级 Embedding Space Service
        embedding_space_service = Mock(
            spec=EmbeddingSpaceService
        )

        # 当前运行时独立的 Tool Registry
        registry = ToolRegistry()

        # 模拟 MCP Provider
        provider = Mock()

        runtime = create_tool_runtime(
            session=session,
            embedding_space_service=embedding_space_service,
            tool_registry=registry,
            provider=provider,
        )

        # 1. Runtime 组件创建成功
        self.assertIsInstance(
            runtime.catalog_service,
            ToolCatalogService,
        )

        self.assertIsInstance(
            runtime.discovery_service,
            ToolDiscoveryService,
        )

        self.assertIsInstance(
            runtime.adapter,
            MCPToolAdapter,
        )

        # 2. Catalog 和 Discovery 使用同一个 Session
        self.assertIs(
            runtime.catalog_service.repository.session,
            session,
        )

        self.assertIs(
            runtime.discovery_service.repository.session,
            session,
        )

        # 3. Adapter 使用当前 CatalogService
        self.assertIs(
            runtime.adapter.catalog_service,
            runtime.catalog_service,
        )

        # 4. Adapter 和 Runtime 使用同一个 Registry
        self.assertIs(
            runtime.adapter.tool_registry,
            registry,
        )

        self.assertIs(
            runtime.registry,
            registry,
        )

        # 5. Provider 保持一致
        self.assertIs(
            runtime.adapter.mcp_provider,
            provider,
        )

        self.assertIs(
            runtime.catalog_service.provider,
            provider,
        )

        print("[PASS] Runtime 组件创建成功")
        print("[PASS] Catalog 和 Discovery 共享 Session")
        print("[PASS] Adapter 使用当前 CatalogService")
        print("[PASS] ToolRegistry 注入正确")
        print("[PASS] MCP Provider 注入正确")


if __name__ == "__main__":
    unittest.main(verbosity=2)
