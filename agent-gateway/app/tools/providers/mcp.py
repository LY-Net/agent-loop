
"""
MCP Provider

基于 MCP Python SDK 实现远程 MCP Server 接入。

支持：
1. Streamable HTTP。
2. SSE（无认证模式，保持原有兼容性）。
3. Authorization Bearer Token。
4. 自动初始化 MCP Session。
5. 工具列表发现和远程调用。
6. MCP 响应统一转换。
"""

from contextlib import asynccontextmanager
from typing import Any

import httpx2

from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.client.sse import sse_client

from app.tools.providers.base import BaseToolProvider
from app.tools.providers.credentials import credential_resolver


class MCPProvider(BaseToolProvider):
    """远程 MCP Server Provider。"""

    @staticmethod
    def _normalize_annotations(annotations: Any) -> dict[str, Any]:
        """把 MCP ToolAnnotations 转换为可持久化字典。"""

        if annotations is None:
            return {}

        if isinstance(annotations, dict):
            return dict(annotations)

        model_dump = getattr(annotations, "model_dump", None)

        if callable(model_dump):
            return model_dump(
                mode="json",
                by_alias=True,
                exclude_none=True,
            )

        normalized = {}

        for attribute, key in (
            ("read_only_hint", "readOnlyHint"),
            ("destructive_hint", "destructiveHint"),
            ("idempotent_hint", "idempotentHint"),
            ("open_world_hint", "openWorldHint"),
        ):
            value = getattr(annotations, attribute, None)

            if value is not None:
                normalized[key] = value

        return normalized

    @staticmethod
    def _normalize_content(content: Any) -> list[Any]:
        """把 MCP SDK 内容块转换为 JSON 可序列化结构。"""

        if content is None:
            return []

        items = content if isinstance(content, list) else [content]
        normalized = []

        for item in items:
            if isinstance(item, dict):
                normalized.append(dict(item))
                continue

            model_dump = getattr(item, "model_dump", None)

            if callable(model_dump):
                normalized.append(model_dump(
                    mode="json",
                    by_alias=True,
                    exclude_none=True,
                ))
                continue

            normalized.append(item)

        return normalized

    @staticmethod
    def _validate_url(server_url: str) -> None:
        """校验 MCP Server URL。"""

        if not server_url:
            raise ValueError("MCP Server URL 不能为空")

        if not server_url.startswith(("http://", "https://")):
            raise ValueError(
                f"不支持的 MCP Server URL: {server_url}"
            )

    @staticmethod
    def _normalize_tool(tool: Any) -> dict[str, Any]:
        """将 MCP Tool 对象转换为 Gateway 统一格式。"""

        if isinstance(tool, dict):
            name = tool.get("name")
            description = tool.get("description")
            input_schema = (
                tool.get("input_schema")
                or tool.get("inputSchema")
                or {}
            )
            metadata = dict(tool.get("metadata") or {})
            annotations = tool.get("annotations")
        else:
            name = getattr(tool, "name", None)
            description = getattr(tool, "description", None)
            input_schema = (
                getattr(tool, "input_schema", None)
                or getattr(tool, "inputSchema", None)
                or {}
            )
            metadata = dict(
                getattr(tool, "metadata", None) or {}
            )
            annotations = getattr(tool, "annotations", None)

        if not name:
            raise ValueError("MCP Tool 缺少 name 字段")

        normalized_annotations = (
            MCPProvider._normalize_annotations(annotations)
        )

        if normalized_annotations:
            metadata["annotations"] = normalized_annotations

        return {
            "name": name,
            "description": description or "",
            "input_schema": input_schema,
            "metadata": metadata,
        }

    @staticmethod
    def _normalize_result(result: Any) -> dict[str, Any]:
        """将 MCP CallToolResult 转换为统一结果格式。"""

        if isinstance(result, dict):
            structured_content = result.get(
                "structured_content"
            )
            if structured_content is None:
                structured_content = result.get(
                    "structuredContent"
                )
            content = MCPProvider._normalize_content(
                result.get("content", [])
            )
            is_error = (
                result.get("is_error")
                if "is_error" in result
                else result.get("isError", False)
            )
        else:
            structured_content = getattr(
                result,
                "structured_content",
                None,
            )
            if structured_content is None:
                structured_content = getattr(
                    result,
                    "structuredContent",
                    None,
                )
            content = MCPProvider._normalize_content(
                getattr(result, "content", [])
            )
            is_error = getattr(
                result,
                "is_error",
                getattr(result, "isError", False),
            )

        return {
            "success": not bool(is_error),
            "structured_content": structured_content,
            "content": content,
            "is_error": bool(is_error),
        }

    @asynccontextmanager
    async def _create_transport(
        self,
        server_url: str,
        transport: str,
        authentication_ref: str | None = None,
    ):
        """
        创建 MCP Transport。

        Streamable HTTP：
            使用 httpx2.AsyncClient 注入认证 Header。

        SSE：
            保留原有无认证连接方式。
            当前不支持 SSE 认证。
        """

        credential = credential_resolver.resolve(
            authentication_ref
        )

        if transport == "streamable_http":

            headers = {}

            if credential:
                headers["Authorization"] = (
                    f"Bearer {credential}"
                )

            if headers:
                # 使用 httpx2，而不是标准 httpx。
                # 当前 MCP SDK 的 streamable_http_client
                # 要求接收 httpx2.AsyncClient。
                async with httpx2.AsyncClient(
                    headers=headers,
                    trust_env=False,
                ) as http_client:

                    async with streamable_http_client(
                        server_url,
                        http_client=http_client,
                    ) as streams:
                        yield streams
            else:
                async with streamable_http_client(
                    server_url
                ) as streams:
                    yield streams

            return

        if transport == "sse":

            if credential:
                raise ValueError(
                    "当前 MCP Provider 暂不支持 SSE 认证，"
                    "请将该 Server 配置为 streamable_http"
                )

            async with sse_client(server_url) as streams:
                yield streams

            return

        raise ValueError(
            f"不支持的 MCP 传输协议: {transport}"
        )

    async def list_tools(
        self,
        server_url: str,
        transport: str = "streamable_http",
        authentication_ref: str | None = None,
    ) -> list[dict[str, Any]]:
        """获取 MCP Server 暴露的工具列表。"""

        self._validate_url(server_url)

        try:
            async with self._create_transport(
                server_url,
                transport,
                authentication_ref,
            ) as (read_stream, write_stream):

                async with ClientSession(
                    read_stream,
                    write_stream,
                ) as session:

                    await session.initialize()

                    result = await session.list_tools()

                    return [
                        self._normalize_tool(tool)
                        for tool in result.tools
                    ]

        except Exception as exc:
            # 不在异常中输出认证凭证。
            raise RuntimeError(
                "MCP 工具发现失败，"
                f"Server URL: {server_url}，"
                f"Transport: {transport}，"
                f"原因: {exc}"
            ) from exc

    async def call_tool(
        self,
        server_url: str,
        tool_name: str,
        arguments: dict[str, Any],
        transport: str = "streamable_http",
        authentication_ref: str | None = None,
    ) -> dict[str, Any]:
        """调用 MCP Server 上的指定工具。"""

        self._validate_url(server_url)

        try:
            async with self._create_transport(
                server_url,
                transport,
                authentication_ref,
            ) as (read_stream, write_stream):

                async with ClientSession(
                    read_stream,
                    write_stream,
                ) as session:

                    await session.initialize()

                    result = await session.call_tool(
                        tool_name,
                        arguments=arguments,
                    )

                    return self._normalize_result(result)

        except Exception as exc:
            raise RuntimeError(
                "MCP 工具调用失败，"
                f"Server URL: {server_url}，"
                f"Tool: {tool_name}，"
                f"Transport: {transport}，"
                f"原因: {exc}"
            ) from exc


# 全局 MCP Provider 实例
mcp_provider = MCPProvider()
