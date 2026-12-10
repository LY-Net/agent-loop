
"""
Tool Dispatcher

职责：
1. 接收 ExecutionEngine 传入的 TOOL_CALL Step。
2. 查找系统内置工具。
3. 通过 ToolDiscoveryService 动态发现 MCP 工具。
4. 通过 MCPToolAdapter 加载完整工具定义。
5. 处理工具匹配歧义。
6. 检查工具执行确认要求。
7. 校验工具参数。
8. 调用具体业务 Handler。
9. 返回统一执行结果。

工具注册中心的职责边界：

- 全局 ToolRegistry：管理系统内置工具。
- ToolRuntime.registry：管理当前请求动态加载的 MCP 工具。
- ToolDiscoveryService：负责发现 MCP 工具，不负责执行。
- MCPToolAdapter：负责将 Catalog 工具转换为运行时 ToolDefinition。
"""

import asyncio
import json
import logging
from typing import Any

from pydantic import ValidationError

from app.core.config import settings
from app.observability.recorder import observe_span
from app.tools.registry import ToolRegistry, tool_registry
from app.tools.catalog.schemas import (
    ToolDiscoveryQuery,
    ToolProviderType,
)
from app.tools.argument_resolver import tool_argument_resolver
from app.tools.result_normalizer import tool_result_normalizer


logger = logging.getLogger(__name__)


class ToolDiscoveryTimeoutError(TimeoutError):
    """工具发现超过允许时限。"""


class ToolExecutionTimeoutError(TimeoutError):
    """单次工具执行超过允许时限。"""


class ToolResultTooLargeError(ValueError):
    """工具返回结果超过 Gateway 可接受大小。"""


class ToolDispatcher:

    RUNTIME_CONTEXT_KEY = "_tool_runtime"

    def __init__(
        self,
        registry: ToolRegistry,
    ):
        self.registry = registry
        self.argument_resolver = tool_argument_resolver

    # ========================================================
    # 1. 工具执行可靠性策略
    # ========================================================

    @staticmethod
    def _get_execution_policy(tool: Any) -> dict[str, Any]:
        metadata = tool.metadata or {}
        policy = metadata.get("execution_policy") or {}

        if not isinstance(policy, dict):
            policy = {}

        def bounded_float(
            key: str,
            default: float,
            allow_zero: bool = False,
        ) -> float:
            value = policy.get(key, default)

            if isinstance(value, bool):
                return default

            try:
                normalized = float(value)
            except (TypeError, ValueError):
                return default

            if normalized < 0 or (
                normalized == 0
                and not allow_zero
            ):
                return default

            # 工具或 Server 只能缩短全局安全上限，不能放大。
            return min(normalized, default)

        def bounded_int(
            key: str,
            default: int,
            minimum: int = 0,
        ) -> int:
            value = policy.get(key, default)

            if isinstance(value, bool):
                return default

            try:
                normalized = int(value)
            except (TypeError, ValueError):
                return default

            if normalized < minimum:
                return default

            return min(normalized, default)

        return {
            "timeout_seconds": bounded_float(
                "timeout_seconds",
                settings.TOOL_EXECUTION_TIMEOUT,
            ),
            "max_retries": bounded_int(
                "max_retries",
                settings.TOOL_MAX_RETRIES,
            ),
            "retry_backoff_seconds": bounded_float(
                "retry_backoff_seconds",
                settings.TOOL_RETRY_BACKOFF,
                allow_zero=True,
            ),
            "max_result_bytes": bounded_int(
                "max_result_bytes",
                settings.TOOL_RESULT_MAX_BYTES,
                minimum=1,
            ),
        }

    @staticmethod
    def _is_retry_safe(tool: Any) -> bool:
        """只允许明确只读或幂等且非破坏的工具自动重试。"""

        metadata = tool.metadata or {}
        annotations = metadata.get("annotations") or {}

        if not isinstance(annotations, dict):
            annotations = {}

        destructive = annotations.get(
            "destructiveHint",
            annotations.get("destructive_hint"),
        )

        if destructive is True:
            return False

        read_only = annotations.get(
            "readOnlyHint",
            annotations.get("read_only_hint"),
        )
        idempotent = annotations.get(
            "idempotentHint",
            annotations.get("idempotent_hint"),
        )

        return (
            metadata.get("retry_safe") is True
            or read_only is True
            or idempotent is True
        )

    @staticmethod
    def _is_retryable_error(error: Exception) -> bool:
        """识别超时和传输层瞬时异常，不重试业务/参数错误。"""

        retryable_names = {
            "BrokenResourceError",
            "ConnectError",
            "ConnectTimeout",
            "ConnectionClosed",
            "EndOfStream",
            "PoolTimeout",
            "ReadError",
            "ReadTimeout",
            "RemoteProtocolError",
            "WriteError",
            "WriteTimeout",
        }
        pending: list[BaseException] = [error]
        visited: set[int] = set()

        while pending:
            current = pending.pop()

            if id(current) in visited:
                continue

            visited.add(id(current))

            if isinstance(
                current,
                (ToolExecutionTimeoutError, TimeoutError, ConnectionError),
            ):
                return True

            if getattr(current, "retryable", False) is True:
                return True

            if type(current).__name__ in retryable_names:
                return True

            nested_errors = getattr(current, "exceptions", None)

            if isinstance(nested_errors, (list, tuple)):
                pending.extend(
                    item
                    for item in nested_errors
                    if isinstance(item, BaseException)
                )

            if current.__cause__ is not None:
                pending.append(current.__cause__)
            elif current.__context__ is not None:
                pending.append(current.__context__)

        return False

    @staticmethod
    def _validate_result_size(
        result: dict[str, Any],
        max_result_bytes: int,
        tool_name: str,
    ) -> None:
        try:
            serialized = json.dumps(
                result,
                ensure_ascii=False,
                default=str,
            ).encode("utf-8")
        except (TypeError, ValueError, RecursionError) as exc:
            raise TypeError(
                f"工具 {tool_name} 返回结果无法安全序列化"
            ) from exc

        result_bytes = len(serialized)

        if result_bytes > max_result_bytes:
            raise ToolResultTooLargeError(
                f"工具 {tool_name} 返回结果过大："
                f"{result_bytes} bytes，"
                f"上限 {max_result_bytes} bytes"
            )

    async def _call_handler_with_policy(
        self,
        tool: Any,
        validated_arguments: Any,
        context: Any,
    ) -> tuple[dict[str, Any], int]:
        policy = self._get_execution_policy(tool)
        retry_safe = self._is_retry_safe(tool)
        max_retries = (
            policy["max_retries"]
            if retry_safe
            else 0
        )
        timeout_seconds = policy["timeout_seconds"]
        backoff_seconds = policy["retry_backoff_seconds"]
        last_error: Exception | None = None

        for attempt_index in range(max_retries + 1):
            try:
                async with asyncio.timeout(timeout_seconds):
                    result = await tool.handler(
                        validated_arguments,
                        context,
                    )

                return result, attempt_index + 1

            except asyncio.CancelledError:
                # 调用方取消必须立即向上传播，不能转换成普通失败或重试。
                raise

            except TimeoutError as exc:
                last_error = ToolExecutionTimeoutError(
                    f"工具 {tool.name} 执行超时："
                    f"{timeout_seconds:g} 秒"
                )
                last_error.__cause__ = exc

            except Exception as exc:
                last_error = exc

            try:
                setattr(last_error, "attempt_count", attempt_index + 1)
            except (AttributeError, TypeError):
                pass

            can_retry = (
                attempt_index < max_retries
                and self._is_retryable_error(last_error)
            )

            if not can_retry:
                raise last_error

            if backoff_seconds > 0:
                await asyncio.sleep(
                    backoff_seconds * (2 ** attempt_index)
                )

        raise RuntimeError("工具执行可靠性策略进入不可达状态")

    async def _mark_mcp_server_execution_error(
        self,
        tool: Any,
        context: Any,
    ) -> None:
        metadata = tool.metadata or {}

        if metadata.get("provider_type") != "mcp":
            return

        server_id = metadata.get("server_id")
        runtime = self._get_runtime(context)
        catalog_service = getattr(
            runtime,
            "catalog_service",
            None,
        )

        if not server_id or catalog_service is None:
            return

        marker = getattr(
            catalog_service,
            "mark_server_execution_error",
            None,
        )

        if not callable(marker):
            return

        try:
            await marker(str(server_id))
        except Exception as exc:
            # 状态回写失败不能覆盖原始工具异常。
            logger.warning(
                "MCP Server 运行错误状态回写失败："
                "server_id=%s, error_type=%s",
                server_id,
                type(exc).__name__,
            )

    # ========================================================
    # 2. 获取当前请求的 Tool Runtime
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
    # 2. 提取工具发现条件
    # ========================================================

    @staticmethod
    def _get_tool_query(
        step: Any,
        context: Any,
    ) -> str:
        """
        获取工具发现所使用的自然语言查询。

        优先级：
        1. step.input_data.query
        2. step.description
        3. context.user_input

        注意：
        user_input 属于 ExecutionContext，
        不能从 ExecutionStep 中获取。
        """

        input_data = step.input_data or {}

        query = input_data.get("query")

        if query and str(query).strip():
            return str(query).strip()

        description = getattr(
            step,
            "description",
            "",
        )

        if description and str(description).strip():
            return str(description).strip()

        context_query = getattr(
            context,
            "user_input",
            "",
        )

        return str(context_query).strip()

    @staticmethod
    def _get_required_capabilities(
        step: Any,
    ) -> list[str]:
        """
        获取当前工具调用要求的能力标签。
        """

        input_data = step.input_data or {}

        capabilities = (
            input_data.get("required_capabilities")
            or getattr(
                step,
                "required_capabilities",
                [],
            )
            or []
        )

        return list(
            dict.fromkeys(
                str(item).strip()
                for item in capabilities
                if item and str(item).strip()
            )
        )

    # ========================================================
    # 3. 查找已经加载的 MCP 工具
    # ========================================================

    @staticmethod
    def _find_runtime_tool(
        runtime: Any,
        tool_name: str,
    ):
        """
        在当前请求的 Runtime Registry 中查找 MCP 工具。

        MCP 工具的内部名称可能是：

            mcp_serverid_paperSearch

        远端原始名称则可能是：

            paperSearch

        因此需要同时检查内部名称和 remote_tool_name。
        """

        if runtime is None:
            return None

        matched = []

        for tool in runtime.registry.list_tools():

            metadata = tool.metadata or {}

            remote_name = metadata.get(
                "remote_tool_name"
            )

            if (
                tool.name == tool_name
                or remote_name == tool_name
            ):
                matched.append(tool)

        if len(matched) > 1:
            raise ValueError(
                f"发现多个同名 MCP 工具：{tool_name}，"
                "请使用 tool_id 明确指定工具"
            )

        return matched[0] if matched else None

    # ========================================================
    # 4. 解析工具
    # ========================================================

    async def _resolve_tool(
        self,
        step: Any,
        context: Any,
    ):
        """
        工具解析优先级：

        A. 显式指定 tool_id
           直接从 Catalog 加载 MCP 工具。

        B. 显式指定 tool_name
           优先查找内置工具，再查找当前 Runtime 中
           已加载的 MCP 工具。

        C. 自动发现
           内置工具按 capabilities 匹配；
           MCP 工具通过 Discovery 语义检索。

        如果最终存在多个候选，不自动选择。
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
                    "无法通过 tool_id 加载 MCP 工具"
                )

            return await runtime.adapter.load_tool(
                str(tool_id)
            )

        # ----------------------------------------------------
        # B. 显式指定 tool_name
        # ----------------------------------------------------

        tool_name = input_data.get("tool_name")

        if tool_name:

            # 先查找内置工具。
            builtin_tool = self.registry.get(
                tool_name
            )

            if builtin_tool is not None:
                return builtin_tool

            # 再查找当前请求已经加载的 MCP 工具。
            runtime_tool = self._find_runtime_tool(
                runtime,
                tool_name,
            )

            if runtime_tool is not None:
                return runtime_tool

            raise ValueError(
                f"找不到指定工具：{tool_name}"
            )

        # ----------------------------------------------------
        # C. 获取自动发现条件
        # ----------------------------------------------------

        required_capabilities = (
            self._get_required_capabilities(step)
        )

        query_text = self._get_tool_query(
            step,
            context,
        )

        if not query_text and not required_capabilities:
            raise ValueError(
                "工具发现至少需要 query 或 "
                "required_capabilities"
            )

        # ----------------------------------------------------
        # D. 查找内置工具
        # ----------------------------------------------------

        builtin_candidates = []

        # 没有明确能力标签时，不把所有内置工具
        # 都当成候选，避免产生大量无意义候选。
        if required_capabilities:

            builtin_candidates = (
                self.registry.find_by_capabilities(
                    required_capabilities
                )
            )

        # ----------------------------------------------------
        # E. 通过 Discovery 发现 MCP 工具
        # ----------------------------------------------------

        mcp_candidates = []

        if runtime is not None:

            discovery_query = ToolDiscoveryQuery(
                query=query_text,
                capabilities=required_capabilities,
                keywords=required_capabilities,
                provider_types=[
                    ToolProviderType.MCP
                ],
                top_k=10,
            )

            discovery_response = (
                await runtime.discovery_service.discover(
                    discovery_query
                )
            )

            mcp_candidates = (
                discovery_response.results
            )

        # ----------------------------------------------------
        # F. 合并候选
        # ----------------------------------------------------

        candidates = []

        for tool in builtin_candidates:

            candidates.append({
                "kind": "builtin",
                "name": tool.name,
                "tool_id": None,
                "definition": tool,
                "rrf_score": None,
            })

        for tool in mcp_candidates:

            candidates.append({
                "kind": "mcp",
                "name": tool.name,
                "tool_id": str(tool.tool_id),
                "definition": None,
                "rrf_score": tool.rrf_score,
            })

        # ----------------------------------------------------
        # G. 没有候选
        # ----------------------------------------------------

        if not candidates:
            raise ValueError(
                "没有找到满足要求的工具。"
                f" query={query_text!r},"
                f" capabilities={required_capabilities}"
            )

        # ----------------------------------------------------
        # H. 候选来源检查与选择
        # ----------------------------------------------------

        # 内置工具与 MCP 工具来自不同的匹配体系，
        # 不直接比较两类候选的分数。
        if builtin_candidates and mcp_candidates:
            raise ValueError(
                "同时发现内置工具和 MCP 工具候选，"
                "需要进一步判断工具来源"
            )

        # ----------------------------------------------------
        # H1. 内置工具候选
        # ----------------------------------------------------

        if builtin_candidates:

            # 内置工具目前没有独立的语义排序分数。
            # 多个候选时必须明确报告歧义，不能任意选择。
            if len(builtin_candidates) > 1:

                descriptions = [
                    {
                        "name": tool.name,
                        "capabilities": tool.capabilities,
                    }
                    for tool in builtin_candidates
                ]

                raise ValueError(
                    "发现多个内置工具候选，"
                    "无法可靠确定目标工具。"
                    f" 候选工具：{descriptions}"
                )

            selected = candidates[0]

        # ----------------------------------------------------
        # H2. MCP 工具候选
        # ----------------------------------------------------

        else:

            # Discovery 已经通过 RRF 完成融合排序。
            # 这里按 RRF 得分降序排列。
            candidates.sort(
                key=lambda item: (
                    item["rrf_score"]
                    if item["rrf_score"] is not None
                    else float("-inf")
                ),
                reverse=True,
            )

            if len(candidates) > 1:

                first = candidates[0]
                second = candidates[1]

                first_score = first["rrf_score"]
                second_score = second["rrf_score"]

                # 缺少有效分数时，不进行不可靠的排序选择。
                if (
                    first_score is None
                    or second_score is None
                ):
                    raise ValueError(
                        "多个 MCP 工具候选缺少有效 RRF 分数，"
                        "无法可靠确定目标工具"
                    )

                # RRF 分数相同或极其接近时，不盲目选择。
                score_gap = first_score - second_score

                if score_gap <= 0.0001:

                    descriptions = [
                        {
                            "name": item["name"],
                            "tool_id": item["tool_id"],
                            "rrf_score": item["rrf_score"],
                        }
                        for item in candidates[:5]
                    ]

                    raise ValueError(
                        "工具发现结果过于接近，"
                        "无法可靠确定目标工具。"
                        f" 候选工具：{descriptions}"
                    )

            selected = candidates[0]

        # ----------------------------------------------------
        # I. 返回唯一候选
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
    # 5. 解析工具参数
    # ========================================================

    @staticmethod
    def _resolve_arguments(
        step: Any,
    ) -> dict[str, Any]:

        input_data = step.input_data or {}

        arguments = input_data.get(
            "arguments",
            {},
        )

        if not isinstance(arguments, dict):
            raise ValueError(
                "TOOL_CALL 的 arguments 必须是字典"
            )

        return arguments

    @staticmethod
    def _remove_null_optional_arguments(
        arguments: dict[str, Any],
        tool: Any,
    ) -> dict[str, Any]:
        """
        删除非必填字段中值为 None 的参数。

        MCP JSON Schema 中：
        - required 字段不能随意删除。
        - 非 required 字段可以不传。
        - 非必填字段显式传 None，可能导致 Pydantic
          将 None 当成实际值进行类型校验并失败。

        因此只删除非必填字段的 None，不影响必填字段校验。
        """

        model_fields = tool.input_model.model_fields

        normalized = {}

        for key, value in arguments.items():

            field_info = model_fields.get(key)

            if (
                value is None
                and field_info is not None
                and not field_info.is_required()
            ):
                continue

            normalized[key] = value

        return normalized

    # ========================================================
    # 6. 检查工具执行确认
    # ========================================================

    @staticmethod
    def _check_confirmation(
        tool: Any,
        context: Any,
    ) -> None:
        """
        检查当前工具是否需要用户确认。

        MCP 工具优先使用 tool_id 作为确认标识，
        避免不同 Server 存在同名工具时发生冲突。

        兼容旧版按工具名称确认的方式。
        """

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

        metadata = tool.metadata or {}

        tool_id = metadata.get("tool_id")

        confirmation_keys = {
            str(tool.name),
        }

        if tool_id:
            confirmation_keys.add(str(tool_id))

        confirmed_keys = {
            str(item)
            for item in confirmed_tools
        }

        if not confirmation_keys.intersection(
            confirmed_keys
        ):
            raise PermissionError(
                f"工具 {tool.name} 需要用户确认后才能执行"
            )

    # ========================================================
    # 7. 执行工具
    # ========================================================

    async def dispatch(
        self,
        step: Any,
        context: Any,
    ) -> dict[str, Any]:

        input_data = step.input_data or {}
        query = self._get_tool_query(step, context)
        capabilities = self._get_required_capabilities(step)

        async with observe_span(
            "tool_discovery",
            "tool_discovery",
            {
                "step_id": (
                    str(step.step_id)
                    if getattr(step, "step_id", None) is not None
                    else None
                ),
                "query": query,
                "required_capabilities": capabilities,
                "requested_tool_id": input_data.get("tool_id"),
                "requested_tool_name": input_data.get("tool_name"),
            },
        ) as discovery_span:
            try:
                async with asyncio.timeout(
                    settings.TOOL_DISCOVERY_TIMEOUT
                ):
                    tool = await self._resolve_tool(
                        step,
                        context,
                    )
            except TimeoutError as exc:
                raise ToolDiscoveryTimeoutError(
                    "工具发现超时："
                    f"{settings.TOOL_DISCOVERY_TIMEOUT:g} 秒"
                ) from exc

            metadata = tool.metadata or {}
            discovery_span.set_output({
                "tool_name": (
                    metadata.get("remote_tool_name")
                    or tool.name
                ),
                "tool_id": metadata.get("tool_id"),
                "provider_type": metadata.get(
                    "provider_type",
                    "builtin",
                ),
            })

        async with observe_span(
            "tool_execution",
            "tool_execution",
            {
                "step_id": (
                    str(step.step_id)
                    if getattr(step, "step_id", None) is not None
                    else None
                ),
                "tool_name": (
                    metadata.get("remote_tool_name")
                    or tool.name
                ),
                "tool_id": metadata.get("tool_id"),
                "provider_type": metadata.get(
                    "provider_type",
                    "builtin",
                ),
                "arguments": input_data.get("arguments", {}),
            },
        ) as execution_span:
            result = await self._execute_tool(
                tool,
                step,
                context,
            )
            normalized_result = result.get("normalized_result", {})
            normalized_data = (
                normalized_result.get("data")
                if isinstance(normalized_result, dict)
                else None
            )
            result_summary = (
                {
                    "is_error": normalized_result.get("is_error"),
                    "data_type": type(normalized_data).__name__,
                    "content_items": len(
                        normalized_result.get("content") or []
                    ),
                    "text_items": len(
                        normalized_result.get("text") or []
                    ),
                }
                if isinstance(normalized_result, dict)
                else {}
            )
            execution_span.set_output({
                "tool_name": result.get("tool_name"),
                "tool_id": result.get("tool_id"),
                "provider_type": result.get("provider_type"),
                "success": result.get("success"),
                "attempt_count": result.get("attempt_count"),
                "retried": result.get("retried"),
                "result_summary": result_summary,
            })

            return result

    async def _execute_tool(
        self,
        tool: Any,
        step: Any,
        context: Any,
    ) -> dict[str, Any]:

        # ----------------------------------------------------
        # B. 检查执行确认
        # ----------------------------------------------------

        self._check_confirmation(
            tool,
            context,
        )

        metadata = tool.metadata or {}
        provider_type = metadata.get(
            "provider_type",
            "builtin",
        )

        # C. 提取原始参数
        raw_arguments = self._resolve_arguments(step)

        # 删除非必填参数中的 None，避免无意义的空值
        # 进入 Pydantic 类型校验。
        raw_arguments = self._remove_null_optional_arguments(
            raw_arguments,
            tool,
        )

        # D. 先尝试直接校验
        try:
            validated_arguments = tool.validate_input(
                raw_arguments
            )

        except ValidationError:
            metadata = tool.metadata or {}

            # 只对 MCP 工具进行动态参数适配。
            if metadata.get("provider_type") != "mcp":
                raise

            user_request = self._get_tool_query(
                step,
                context,
            )

            # 模型可能仍然返回可选字段的 null。
            # 在最终校验前再次清理，保证参数符合工具 Schema。
            resolved_arguments = (
                await self.argument_resolver.resolve(
                    user_request=user_request,
                    raw_arguments=raw_arguments,
                    tool=tool,
                )
            )

            # 最终校验前再次清理非必填字段中的 None。
            resolved_arguments = (
                self._remove_null_optional_arguments(
                    resolved_arguments,
                    tool,
                )
            )

            # 再次进行最终参数校验。
            validated_arguments = tool.validate_input(
                resolved_arguments
            )

        # ----------------------------------------------------
        # E. 执行 Handler
        # ----------------------------------------------------

        try:
            result, attempt_count = (
                await self._call_handler_with_policy(
                    tool,
                    validated_arguments,
                    context,
                )
            )
        except Exception as exc:
            if self._is_retryable_error(exc):
                await self._mark_mcp_server_execution_error(
                    tool,
                    context,
                )
            raise

        # ----------------------------------------------------
        # F. 检查返回值
        # ----------------------------------------------------

        if not isinstance(result, dict):
            raise TypeError(
                f"工具 {tool.name} 返回值必须是字典，"
                f"当前类型：{type(result).__name__}"
            )

        execution_policy = self._get_execution_policy(tool)
        self._validate_result_size(
            result=result,
            max_result_bytes=execution_policy["max_result_bytes"],
            tool_name=tool.name,
        )

        # ----------------------------------------------------
        # G. 获取工具元数据
        # ----------------------------------------------------

        remote_tool_name = metadata.get(
            "remote_tool_name"
        )

        # ----------------------------------------------------
        # H. 统一标准化工具结果
        # ----------------------------------------------------

        # 注意：
        # 1. 必须将 provider_type 传给 Normalizer。
        # 2. MCP 协议错误也属于有效的工具执行结果，
        #    不应该在标准化之前抛弃。
        # 3. 原始结果 result 始终保留，方便日志追踪。
        # 4. 是否重试、澄清或终止，由上层 Agent Loop 决定。

        normalized_result = tool_result_normalizer.normalize(
            result,
            provider_type=provider_type,
        )
        self._validate_result_size(
            result=normalized_result,
            max_result_bytes=execution_policy["max_result_bytes"],
            tool_name=tool.name,
        )

        # ----------------------------------------------------
        # I. 返回统一执行结果
        # ----------------------------------------------------

        return {
            "tool_name": remote_tool_name or tool.name,
            "tool_id": (
                str(metadata["tool_id"])
                if metadata.get("tool_id")
                else None
            ),
            "provider_type": provider_type,
            "attempt_count": attempt_count,
            "retried": attempt_count > 1,

            # 执行成功与否以标准化结果为准。
            "success": normalized_result["success"],

            # 原始结果完整保留。
            "result": result,

            # 统一结果供 Agent Loop 使用。
            "normalized_result": normalized_result,
        }

    # ========================================================
    # 8. 适配 ExecutorRegistry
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


# ============================================================
# 全局 Dispatcher
# ============================================================

# 全局 Dispatcher 只负责调度。
#
# 内置工具使用全局 ToolRegistry。
# MCP 工具使用 ExecutionContext 注入的 ToolRuntime。
#
# Dispatcher 本身不持有数据库 Session，
# 也不持有请求级 MCP Adapter。
tool_dispatcher = ToolDispatcher(
    registry=tool_registry
)
