
"""
Tool Catalog Server Lifecycle Test

测试内容：
1. 注册 MCP Server，初始状态为 PENDING。
2. 连接成功后，状态更新为 CONNECTED。
3. MCP 同步失败后，状态更新为 ERROR。
4. 断开连接后，状态更新为 DISCONNECTED。

注意：
本测试只验证 Server 生命周期。
真实 MCP 工具同步和 Embedding 持久化由独立集成测试负责。
"""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

from app.embedding.spaces.service import EmbeddingSpaceService

from app.tools.catalog.schemas import (
    ToolProviderType,
    ToolServerStatus,
    ToolServerCreate,
)
from app.tools.catalog.service import ToolCatalogService


class FakeTransaction:
    """模拟 SQLAlchemy AsyncSession.begin() 事务上下文。"""

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        return False


class FakeSession:
    """只模拟本测试所需的 Session 接口。"""

    def begin(self):
        return FakeTransaction()

    def in_transaction(self):
        return False

    async def rollback(self):
        return None


class MockToolCatalogRepository:
    """模拟 Tool Catalog Repository。"""

    def __init__(self):
        self.session = FakeSession()
        self.servers = {}

    async def get_server_by_name(self, name):
        for server in self.servers.values():
            if server.name == name:
                return server
        return None

    async def create_server(self, data):
        server_id = "test-server-001"

        server = SimpleNamespace(
            server_id=server_id,
            name=data.name,
            provider_type=data.provider_type,
            server_url=str(data.server_url),
            description=data.description,
            authentication_ref=data.authentication_ref,
            connection_config=data.connection_config,
            status=ToolServerStatus.PENDING,
        )

        self.servers[server_id] = server
        return server

    async def get_server(self, server_id):
        return self.servers.get(server_id)

    async def update_server_status(self, server_id, status):
        server = self.servers.get(server_id)

        if server is None:
            raise ValueError("Tool Server 不存在")

        server.status = status
        return True


def build_service():
    repository = MockToolCatalogRepository()

    embedding_space_service = AsyncMock(
        spec=EmbeddingSpaceService
    )

    provider = AsyncMock()

    service = ToolCatalogService(
        repository=repository,
        embedding_space_service=embedding_space_service,
        provider=provider,
    )

    return service, repository


async def test_server_lifecycle():

    print("\n========== TOOL SERVER LIFECYCLE TEST ==========")

    service, repository = build_service()

    config = ToolServerCreate(
        name="test-mcp-server",
        provider_type=ToolProviderType.MCP,
        server_url="http://127.0.0.1:9000/mcp",
        description="Server 生命周期测试",
        authentication_ref=None,
        connection_config={},
    )

    # --------------------------------------------------------
    # 1. 注册 Server
    # --------------------------------------------------------

    server = await service.register_server(config)
    server_id = server.server_id

    assert server.status == ToolServerStatus.PENDING

    print("[PASS] Server 注册成功，初始状态为 PENDING")

    # --------------------------------------------------------
    # 2. 模拟同步成功
    # --------------------------------------------------------

    service.sync_server_tools = AsyncMock(
        return_value={
            "created": 2,
            "updated": 0,
            "unavailable": 0,
            "embedding_count": 2,
            "deleted_embedding_count": 0,
        }
    )

    result = await service.connect_server(server_id)

    assert result["success"] is True
    assert result["status"] == ToolServerStatus.CONNECTED.value

    assert (
        repository.servers[server_id].status
        == ToolServerStatus.CONNECTED
    )

    service.sync_server_tools.assert_awaited_once_with(server_id)

    print("[PASS] 同步成功后 Server 状态为 CONNECTED")

    # --------------------------------------------------------
    # 3. 模拟同步失败
    # --------------------------------------------------------

    service.sync_server_tools = AsyncMock(
        side_effect=RuntimeError("模拟 MCP 连接失败")
    )

    try:
        await service.connect_server(server_id)
        raise AssertionError("预期连接失败，但调用成功")
    except RuntimeError as exc:
        assert str(exc) == "模拟 MCP 连接失败"

    assert (
        repository.servers[server_id].status
        == ToolServerStatus.ERROR
    )

    print("[PASS] 同步失败后 Server 状态为 ERROR")

    # --------------------------------------------------------
    # 4. 运行期传输错误只更新 CONNECTED 状态
    # --------------------------------------------------------

    repository.servers[server_id].status = ToolServerStatus.CONNECTED

    marked_error = await service.mark_server_execution_error(
        server_id
    )

    assert marked_error is True
    assert (
        repository.servers[server_id].status
        == ToolServerStatus.ERROR
    )

    marked_again = await service.mark_server_execution_error(
        server_id
    )

    assert marked_again is False
    assert (
        repository.servers[server_id].status
        == ToolServerStatus.ERROR
    )

    print("[PASS] 运行期传输错误安全更新 Server 状态")

    # --------------------------------------------------------
    # 5. 断开 Server
    # --------------------------------------------------------

    disconnected = await service.disconnect_server(server_id)

    assert disconnected is True

    assert (
        repository.servers[server_id].status
        == ToolServerStatus.DISCONNECTED
    )

    print("[PASS] Server 断开后状态为 DISCONNECTED")

    print("\n========== ALL TESTS PASSED ==========")


if __name__ == "__main__":
    asyncio.run(test_server_lifecycle())
