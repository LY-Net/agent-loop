
"""
MCP Tool Adapter

职责：
1. 根据 tool_id 从 Tool Catalog 加载完整工具定义。
2. 检查工具状态和所属 Server 状态。
3. 将 JSON Schema 转换为 Pydantic 参数模型。
4. 构建通用 MCP Handler。
5. 注册到当前请求的 ToolRegistry。

注意：
不为每一个 MCP 工具编写独立 Python Handler。
不把所有 MCP 工具预先加载到 Registry。
"""

from typing import Any, Dict, Type

from pydantic import (
    BaseModel,
    Field,
    create_model,
    ConfigDict,
)

from app.tools.schemas import ToolDefinition
from app.tools.registry import ToolRegistry
from app.tools.catalog.service import ToolCatalogService


class MCPToolAdapter:

    def __init__(
        self,
        catalog_service: ToolCatalogService,
        tool_registry: ToolRegistry,
        mcp_provider: Any,
    ):
        self.catalog_service = catalog_service
        self.tool_registry = tool_registry
        self.mcp_provider = mcp_provider

    @staticmethod
    def _is_read_only_tool(metadata: Dict[str, Any]) -> bool:
        """
        只有被 MCP 明确标记为只读的工具才能自动执行。

        未提供注解或注解类型不正确时采取安全默认值：需要确认。
        """

        annotations = (metadata or {}).get("annotations")

        if not isinstance(annotations, dict):
            return False

        read_only_hint = annotations.get(
            "readOnlyHint",
            annotations.get("read_only_hint"),
        )

        destructive_hint = annotations.get(
            "destructiveHint",
            annotations.get("destructive_hint"),
        )

        return (
            read_only_hint is True
            and destructive_hint is not True
        )

    # =====================================================
    # 1. JSON Schema -> Python 类型
    # =====================================================

    @staticmethod
    def _resolve_python_type(
        schema: Dict[str, Any],
    ) -> Type:

        schema_type = schema.get(
            "type",
            "string",
        )

        if isinstance(schema_type, list):
            schema_type = next(
                (
                    item
                    for item in schema_type
                    if item != "null"
                ),
                "string",
            )

        type_mapping = {
            "string": str,
            "integer": int,
            "number": float,
            "boolean": bool,
            "object": dict,
            "array": list,
        }

        return type_mapping.get(
            schema_type,
            Any,
        )

    # =====================================================
    # 2. JSON Schema -> Pydantic Model
    # =====================================================

    @classmethod
    def _build_input_model(
        cls,
        tool_name: str,
        input_schema: Dict[str, Any],
    ) -> Type[BaseModel]:

        properties = input_schema.get(
            "properties",
            {},
        )

        required_fields = set(
            input_schema.get("required", [])
        )

        fields = {}

        for field_name, field_schema in properties.items():

            python_type = cls._resolve_python_type(
                field_schema
            )

            description = field_schema.get(
                "description",
                "",
            )

            if field_name in required_fields:
                default_value = ...
            else:
                default_value = field_schema.get(
                    "default",
                    None,
                )

            fields[field_name] = (
                python_type,
                Field(
                    default=default_value,
                    description=description,
                ),
            )

        model_name = (
            f"MCP_{tool_name}_Input"
            .replace("-", "_")
            .replace(".", "_")
        )

        return create_model(
            model_name,
            __config__=ConfigDict(
                extra="forbid"
            ),
            **fields,
        )

    # =====================================================
    # 3. 构建通用 MCP Handler
    # =====================================================

    def _build_handler(
            self,
            server_url: str,
            transport: str,
            tool_name: str,
            authentication_ref: str | None = None,
    ):
        """
        构建通用 MCP Handler。

        将参数模型转换为字典，调用远程 MCP 工具，
        并将 MCP Provider 的标准化结果原样返回。

        注意：
        必须 return result，否则 Dispatcher 收到 None，
        会将一次成功的远程调用误判为返回值类型错误。
        """

        async def handler(
                input_data: BaseModel,
                context: Any,
        ) -> Dict[str, Any]:
            arguments = input_data.model_dump(
                exclude_none=True
            )

            result = await self.mcp_provider.call_tool(
                server_url=server_url,
                tool_name=tool_name,
                arguments=arguments,
                transport=transport,
                authentication_ref=authentication_ref,
            )

            return result

        return handler

    # =====================================================
    # 4. 加载 MCP 工具
    # =====================================================

    async def load_tool(
        self,
        tool_id: str,
    ) -> ToolDefinition:
        """
        根据 tool_id 加载 MCP 工具。

        加载前检查：
        1. Catalog Tool 必须存在。
        2. Tool 状态必须为 active。
        3. Provider 类型必须为 MCP。
        4. 所属 Server 必须存在。
        5. Server 状态必须为 connected。
        """

        # -------------------------------------------------
        # A. 从 Catalog 加载完整工具定义
        # -------------------------------------------------

        tool = await self.catalog_service.load_tool(
            tool_id
        )

        if not tool:
            raise ValueError(
                f"Catalog 工具不存在或不可用: {tool_id}"
            )

        if tool.provider_type != "mcp":
            raise ValueError(
                f"当前适配器只支持 MCP 工具: "
                f"{tool.provider_type}"
            )

        if not tool.server_id:
            raise ValueError(
                f"MCP 工具缺少 server_id: {tool.name}"
            )

        # -------------------------------------------------
        # B. 获取所属 MCP Server
        # -------------------------------------------------

        server = await self.catalog_service.get_server(
            tool.server_id
        )

        if not server:
            raise ValueError(
                f"MCP Server 不存在: {tool.server_id}"
            )

        # -------------------------------------------------
        # C. 检查 Server 状态
        # -------------------------------------------------

        server_status = getattr(
            server.status,
            "value",
            server.status,
        )

        if server_status != "connected":
            raise RuntimeError(
                f"MCP Server 当前不可执行工具："
                f"{server.name}，状态：{server_status}"
            )

        if not server.server_url:
            raise ValueError(
                f"MCP Server URL 为空: {server.name}"
            )

        # -------------------------------------------------
        # D. 获取传输协议
        # -------------------------------------------------

        connection_config = (
            server.connection_config or {}
        )

        transport = connection_config.get(
            "transport",
            "streamable_http",
        )

        # -------------------------------------------------
        # E. 动态构建参数模型
        # -------------------------------------------------

        input_model = self._build_input_model(
            tool.name,
            tool.input_schema or {},
        )

        # -------------------------------------------------
        # F. 创建通用 Handler
        # -------------------------------------------------

        handler = self._build_handler(
            server_url=str(server.server_url),
            transport=transport,
            tool_name=tool.name,
            authentication_ref=server.authentication_ref,
        )

        # -------------------------------------------------
        # G. 构建运行时 ToolDefinition
        # -------------------------------------------------

        registry_name = self._build_registry_name(
            tool.server_id,
            tool.name,
        )

        catalog_metadata = dict(tool.metadata or {})
        read_only = self._is_read_only_tool(
            catalog_metadata
        )

        runtime_metadata = dict(catalog_metadata)

        execution_policy = {}
        for source_key, target_key in (
            ("tool_timeout_seconds", "timeout_seconds"),
            ("tool_max_retries", "max_retries"),
            ("tool_retry_backoff_seconds", "retry_backoff_seconds"),
            ("tool_result_max_bytes", "max_result_bytes"),
        ):
            if source_key in connection_config:
                execution_policy[target_key] = connection_config[source_key]

        runtime_metadata.update({
            "provider_type": "mcp",
            "tool_id": tool.tool_id,
            "server_id": tool.server_id,
            "server_name": server.name,
            "remote_tool_name": tool.name,
            "transport": transport,
            "source_key": getattr(
                tool,
                "source_key",
                None,
            ),
            "read_only": read_only,
            # 覆盖远端 MCP 元数据中的同名字段，只有 Gateway 管理的
            # Server 配置可以声明额外的重试安全性和执行策略。
            "retry_safe": connection_config.get("retry_safe") is True,
            "execution_policy": execution_policy,
        })

        definition = ToolDefinition(
            name=registry_name,
            description=(
                tool.description
                or f"MCP 工具：{tool.name}"
            ),
            input_model=input_model,
            handler=handler,
            capabilities=tool.capabilities or [],
            requires_confirmation=not read_only,
            metadata=runtime_metadata,
        )

        # -------------------------------------------------
        # H. 注册到当前请求的 ToolRegistry
        # -------------------------------------------------

        # Runtime Factory 注入的是当前请求的 Registry，
        # 不使用全局 Registry 保存 MCP 工具定义。
        if self.tool_registry.has(registry_name):
            self.tool_registry.unregister(registry_name)

        self.tool_registry.register(definition)

        return definition

    # =====================================================
    # 5. 构建 Gateway 内部唯一工具名称
    # =====================================================

    @staticmethod
    def _build_registry_name(
        server_id: str,
        tool_name: str,
    ) -> str:

        server_prefix = (
            server_id.replace("-", "")[:8]
        )

        safe_tool_name = (
            tool_name
            .replace("-", "_")
            .replace(".", "_")
        )

        return f"mcp_{server_prefix}_{safe_tool_name}"
