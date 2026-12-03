
"""
Tool Runtime Factory

负责为一次 Agent 执行创建工具运行时组件。

设计原则：
1. 不在模块导入时创建全局 CatalogService。
2. Catalog 和 Discovery 共享同一个 AsyncSession。
3. MCPToolAdapter 使用当前执行请求的 CatalogService。
4. ToolRegistry 由外部明确传入，避免隐式共享全局状态。
5. MCP Provider 可以复用，但数据库 Session 不能跨请求复用。
"""

from dataclasses import dataclass
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.embedding.spaces.service import EmbeddingSpaceService

from app.tools.catalog.adapter import MCPToolAdapter
from app.tools.catalog.repository import ToolCatalogRepository
from app.tools.catalog.service import ToolCatalogService

from app.tools.discovery.repository import ToolDiscoveryRepository
from app.tools.discovery.service import ToolDiscoveryService

from app.tools.providers.mcp import mcp_provider
from app.tools.registry import ToolRegistry


@dataclass
class ToolRuntime:
    """
    一次 Agent 执行使用的工具运行时组件集合。

    所有组件共享同一个数据库 Session。
    Runtime 的生命周期不能超过该 Session 的生命周期。
    """

    catalog_service: ToolCatalogService
    discovery_service: ToolDiscoveryService
    adapter: MCPToolAdapter
    registry: ToolRegistry


def create_tool_runtime(
    session: AsyncSession,
    embedding_space_service: EmbeddingSpaceService,
    tool_registry: ToolRegistry,
    provider: Any | None = None,
) -> ToolRuntime:
    """
    创建一套 Tool Runtime。

    参数：
        session:
            当前 Agent 执行使用的数据库 Session。

        embedding_space_service:
            应用级共享的 EmbeddingSpaceService。
            它不持有请求级数据库 Session。

        tool_registry:
            当前运行时使用的 ToolRegistry。
            由调用方决定是否包含内置工具。

        provider:
            MCP Provider。
            未传入时使用默认 MCP Provider。

    返回：
        ToolRuntime:
            包含 Catalog、Discovery、Adapter 和 Registry。

    注意：
        本方法只负责装配，不执行数据库查询，
        也不负责创建、提交或关闭数据库事务。
    """

    if session is None:
        raise ValueError("session 不能为空")

    if embedding_space_service is None:
        raise ValueError(
            "embedding_space_service 不能为空"
        )

    if tool_registry is None:
        raise ValueError("tool_registry 不能为空")

    active_provider = provider or mcp_provider

    # --------------------------------------------------
    # 1. 创建 Tool Catalog Service
    # --------------------------------------------------

    catalog_repository = ToolCatalogRepository(
        session=session,
    )

    catalog_service = ToolCatalogService(
        repository=catalog_repository,
        embedding_space_service=embedding_space_service,
        provider=active_provider,
    )

    # --------------------------------------------------
    # 2. 创建 Tool Discovery Service
    # --------------------------------------------------

    discovery_repository = ToolDiscoveryRepository(
        session=session,
    )

    discovery_service = ToolDiscoveryService(
        repository=discovery_repository,
        embedding_space_service=embedding_space_service,
    )

    # --------------------------------------------------
    # 3. 创建 MCP Tool Adapter
    # --------------------------------------------------

    adapter = MCPToolAdapter(
        catalog_service=catalog_service,
        tool_registry=tool_registry,
        mcp_provider=active_provider,
    )

    # --------------------------------------------------
    # 4. 返回统一 Runtime
    # --------------------------------------------------

    return ToolRuntime(
        catalog_service=catalog_service,
        discovery_service=discovery_service,
        adapter=adapter,
        registry=tool_registry,
    )
