
"""
Tool Dispatcher

职责：
1. 接收 ExecutionEngine 传入的 TOOL_CALL Step。
2. 支持从 ToolRegistry 查找内置工具。
3. 支持通过 ToolDiscoveryService 动态发现 MCP 工具。
4. 根据 tool_id 通过 MCPToolAdapter 加载完整工具定义。
5. 处理工具匹配歧义。
6. 检查工具执行确认要求。
7. 校验工具参数。
8. 调用具体业务 Handler。
9. 返回统一结果。

运行时依赖：
当前请求的 ToolRuntime 通过 ExecutionContext.shared_data 注入，
使用内部键 "_tool_runtime"。
"""

from typing import Any

from app.tools.registry import ToolRegistry, tool_registry
from app.tools.catalog.schemas import (
    ToolDiscoveryQuery,
    ToolProviderType,
)


class ToolDispatcher:

    RUNTIME_CONTEXT_KEY = "_tool_runtime"

    def __init__(
        self,
        registry: ToolRegistry,
    ):
        self.registry = registry

    # ========================================================
    # 1. 获取当前请求的 Tool Runtime
    # ========================================================

    @staticmethod
    def _get_runtime(context: Any) -> Any | None:
        shared_data = (
            getattr(context, "shared_data", {}) or {}
        )

        return shared_data.get(
            ToolDispatcher.RUNTIME_CONTEXT_KEY
        )

    # ========================================================
    # 2. 提取工具查询信息
    # ========================================================

    @staticmethod
    def _get_tool_query(step: Any) -> str:
        input_data = step.input_data or {}

        query = input_data.get("query")

        if query and str(query).strip():
            return str(query).strip()

        description = getattr(step, "description", "")

        if description and description.strip():
            return description.strip()

        context_query = getattr(
            step,
            "user_input",
            "",
        )

        return str(context_query).strip()

    @staticmethod
    def _get_required_capabilities(
        step: Any,
    ) -> list[str]:

        input_data = step.input_data or {}

        capabilities = (
            input_data.get("required_capabilities")
            or getattr(step, "required_capabilities", [])
            or []
        )

        return list(dict.fromkeys(capabilities))

    # ========================================================
    # 3. 解析工具
    # ========================================================

    async def _resolve_tool(
        self,
        step: Any,
        context: Any,
    ):
        """
        工具解析优先级：

        1. 显式 tool_id：从 Catalog 加载 MCP 工具。
        2. 显式 tool_name：从 ToolRegistry 获取内置工具。
        3. 自动发现：合并内置工具和 MCP 候选。

        如果自动发现得到多个候选，不自动选择。
        """

        input_data = step.input_data or {}

        runtime = self._get_runtime(context)

        # ----------------------------------------------------
        # A. 显式指定 tool_id
        # ----------------------------------------------------

        tool_id = input_data.get("tool_id")

        if tool_id:
            if runtime is None:
                raise RuntimeError(
                    "当前执行上下文没有注入 ToolRuntime，"
                    "无法加载 MCP 工具"
                )

            return await runtime.adapter.load_tool(
                tool_id
            )

        # ----------------------------------------------------
        # B. 显式指定 tool_name
        # ----------------------------------------------------

        tool_name = input_data.get("tool_name")

        if tool_name:
            tool = self.registry.get(tool_name)

            if tool is None:
                raise ValueError(
                    f"找不到已注册的工具：{tool_name}"
                )

            return tool

        # ----------------------------------------------------
        # C. 收集内置工具候选
        # ----------------------------------------------------

        required_capabilities = (
            self._get_required_capabilities(step)
        )

        builtin_candidates = []

        if required_capabilities:
            builtin_candidates = (
                self.registry.find_by_capabilities(
                    required_capabilities
                )
            )

        # ----------------------------------------------------
        # D. 动态发现 MCP 工具
        # ----------------------------------------------------

        mcp_candidates = []

        if runtime is not None:

            query_text = self._get_tool_query(step)

            if not query_text and not required_capabilities:
                raise ValueError(
                    "工具发现至少需要 query 或 required_capabilities"
                )

            discovery_result = (
                await runtime.discovery_service.discover(
                    ToolDiscoveryQuery(
                        query=query_text,
                        capabilities=required_capabilities,
                        provider_types=[
                            ToolProviderType.MCP
                        ],
                        top_k=10,
                    )
                )
            )

            mcp_candidates = (
                discovery_result.results
            )

        # ----------------------------------------------------
        # E. 合并候选
        # ----------------------------------------------------

        candidates = []

        for tool in builtin_candidates:
            candidates.append({
                "kind": "builtin",
                "name": tool.name,
                "tool_id": None,
                "definition": tool,
            })

        for tool in mcp_candidates:
            candidates.append({
                "kind": "mcp",
                "name": tool.name,
                "tool_id": tool.tool_id,
                "definition": None,
                "rrf_score": tool.rrf_score,
                "matched_by": tool.matched_by,
            })

        if not candidates:
            raise ValueError(
                "没有找到满足要求的工具。"
                f" query={self._get_tool_query(step)!r},"
                f" capabilities={required_capabilities}"
            )

        # ----------------------------------------------------
        # F. 处理候选歧义
        # ----------------------------------------------------

        if len(candidates) > 1:

            descriptions = []

            for item in candidates:
                descriptions.append({
                    "kind": item["kind"],
                    "name": item["name"],
                    "tool_id": item["tool_id"],
                    "rrf_score": item.get("rrf_score"),
                })

            raise ValueError(
                "工具发现存在歧义，需要进一步确认。"
                f"候选工具：{descriptions}"
            )

        selected = candidates[0]

        # ----------------------------------------------------
        # G. 返回唯一候选
        # ----------------------------------------------------

        if selected["kind"] == "builtin":
            return selected["definition"]

        if runtime is None:
            raise RuntimeError(
                "MCP 工具发现成功，但 ToolRuntime 不存在"
            )

        return await runtime.adapter.load_tool(
            selected["tool_id"]
        )

    # ========================================================
    # 4. 解析工具参数
    # ========================================================

    @staticmethod
    def _resolve_arguments(
        step: Any,
    ) -> dict[str, Any]:

        input_data = step.input_data or {}

        arguments = input_data.get("arguments", {})

        if not isinstance(arguments, dict):
            raise ValueError(
                "TOOL_CALL 的 arguments 必须是字典"
            )

        return arguments

    # ========================================================
    # 5. 检查工具执行确认
    # ========================================================

    @staticmethod
    def _check_confirmation(
        tool: Any,
        context: Any,
    ) -> None:

        if not tool.requires_confirmation:
            return

        shared_data = (
            getattr(context, "shared_data", {}) or {}
        )

        confirmed_tools = shared_data.get(
            "confirmed_tools",
            [],
        )

        if not isinstance(
            confirmed_tools,
            (list, set, tuple),
        ):
            raise PermissionError(
                "工具确认信息格式不正确"
            )

        if tool.name not in confirmed_tools:
            raise PermissionError(
                f"工具 {tool.name} 需要用户确认后才能执行"
            )

    # ========================================================
    # 6. 执行工具
    # ========================================================

    async def dispatch(
        self,
        step: Any,
        context: Any,
    ) -> dict[str, Any]:

        # 1. 动态解析工具
        tool = await self._resolve_tool(
            step,
            context,
        )

        # 2. 检查执行确认
        self._check_confirmation(
            tool,
            context,
        )

        # 3. 提取原始参数
        raw_arguments = self._resolve_arguments(
            step
        )

        # 4. Pydantic 参数校验
        validated_arguments = tool.validate_input(
            raw_arguments
        )

        # 5. 执行 Handler
        result = await tool.handler(
            validated_arguments,
            context,
        )

        # 6. 校验返回值
        if not isinstance(result, dict):
            raise TypeError(
                f"工具 {tool.name} 返回值必须是字典"
            )

        # MCP Provider 会将远程工具错误转换为 success=False。
        # 不能将远程调用失败伪装成成功。
        if result.get("success") is False:
            raise RuntimeError(
                f"工具 {tool.name} 执行失败："
                f"{result.get('content') or result}"
            )

        # 7. 统一返回
        return {
            "tool_name": tool.name,
            "tool_id": tool.metadata.get("tool_id"),
            "success": True,
            "result": result,
        }

    # ========================================================
    # 7. 适配 ExecutorRegistry
    # ========================================================

    async def handle_step(
        self,
        step: Any,
        context: Any,
    ) -> dict[str, Any]:

        return await self.dispatch(
            step,
            context,
        )


# 全局 Dispatcher 单例。
#
# 内置工具使用全局 Registry。
# MCP Discovery / Adapter 使用当前请求注入的 ToolRuntime。
tool_dispatcher = ToolDispatcher(
    registry=tool_registry
)
