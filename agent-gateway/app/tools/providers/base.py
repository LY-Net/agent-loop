
"""
Tool Provider 基础接口。

所有远程工具 Provider 使用统一接口。
"""

from abc import ABC, abstractmethod
from typing import Any


class BaseToolProvider(ABC):
    """所有工具 Provider 的抽象基类。"""

    @abstractmethod
    async def list_tools(
        self,
        server_url: str,
        transport: str = "streamable_http",
        authentication_ref: str | None = None,
    ) -> list[dict[str, Any]]:
        """获取远程服务提供的工具列表。"""
        raise NotImplementedError

    @abstractmethod
    async def call_tool(
        self,
        server_url: str,
        tool_name: str,
        arguments: dict[str, Any],
        transport: str = "streamable_http",
        authentication_ref: str | None = None,
    ) -> dict[str, Any]:
        """执行指定远程工具。"""
        raise NotImplementedError
