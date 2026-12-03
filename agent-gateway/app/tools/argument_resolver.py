
"""
MCP 工具参数适配器。

职责：
1. 将 Planner 的通用参数转换为具体工具所需的参数。
2. 根据工具 JSON Schema 生成参数。
3. 清理非必填字段中无意义的 None。
4. 使用工具自身的 Pydantic Schema 进行最终校验。

设计原则：
- 不针对任何具体 MCP Server 编写特殊逻辑。
- 不根据工具名称判断参数。
- 只根据工具自身的 Schema 判断参数是否合法。
"""

import json
import logging
import re
from typing import Any

from pydantic import BaseModel

from app.llm.client import LLMClient
from app.llm.deepseek import deepseek_client
from app.tools.schemas import ToolDefinition


logger = logging.getLogger(__name__)


class ToolArgumentResolver:

    def __init__(self, llm_client: LLMClient):
        self.llm_client = llm_client

    @staticmethod
    def _remove_null_optional_arguments(
        arguments: dict[str, Any],
        tool: ToolDefinition,
    ) -> dict[str, Any]:
        """
        删除非必填字段中值为 None 的参数。

        例如：

        原始参数：
        {
            "name": "Salt Lake County",
            "state": None,
            "address": None
        }

        如果 state 和 address 在工具 Schema 中
        都不是 required，则转换为：

        {
            "name": "Salt Lake County"
        }

        注意：
        1. 只删除 Schema 中存在的可选字段。
        2. 必填字段的 None 不删除，交给 Pydantic 报错。
        3. 未知字段不删除，保留 extra="forbid" 的校验能力。
        """

        model_fields = tool.input_model.model_fields

        normalized_arguments = {}

        for key, value in arguments.items():

            field_info = model_fields.get(key)

            if (
                value is None
                and field_info is not None
                and not field_info.is_required()
            ):
                continue

            normalized_arguments[key] = value

        return normalized_arguments

    async def resolve(
        self,
        user_request: str,
        raw_arguments: dict[str, Any],
        tool: ToolDefinition,
    ) -> dict[str, Any]:
        """
        根据用户请求、原始参数和工具 Schema，
        生成目标工具需要的参数。
        """

        if not isinstance(raw_arguments, dict):
            raise TypeError(
                "工具原始参数必须是字典"
            )

        schema = tool.get_input_schema()

        messages = [
            {
                "role": "system",
                "content": (
                    "你是一个通用工具参数适配器。"
                    "你的任务是把用户请求和通用业务参数转换为"
                    "目标工具要求的 JSON 参数。\n"
                    "\n"
                    "规则：\n"
                    "1. 严格遵守提供的工具描述和 JSON Schema。\n"
                    "2. 只能输出 Schema 中定义的字段。\n"
                    "3. 不得编造用户未提供的信息。\n"
                    "4. 可以从用户原始请求中提取明确的实体。\n"
                    "5. 不要把业务意图、能力标签或账户上下文"
                    "作为工具参数，除非 Schema 明确要求。\n"
                    "6. 对于没有明确值的可选字段，优先省略，"
                    "不要输出 null。\n"
                    "7. 对于缺少的必填参数，不要猜测，"
                    "保留缺失状态，让后续校验明确报错。\n"
                    "8. 必须输出合法 JSON 对象，不要输出 Markdown。"
                ),
            },
            {
                "role": "user",
                "content": json.dumps(
                    {
                        "user_request": user_request,
                        "raw_arguments": raw_arguments,
                        "tool": {
                            "name": tool.name,
                            "description": tool.description,
                            "input_schema": schema,
                        },
                    },
                    ensure_ascii=False,
                    default=str,
                ),
            },
        ]

        response = await self.llm_client.chat(
            messages=messages,
            temperature=0,
            max_tokens=1000,
        )

        content = (response.content or "").strip()

        content = re.sub(
            r"^```(?:json)?\s*",
            "",
            content,
            flags=re.IGNORECASE,
        )

        content = re.sub(
            r"\s*```$",
            "",
            content,
        )

        try:
            arguments = json.loads(content)

        except json.JSONDecodeError as exc:
            raise ValueError(
                "工具参数适配失败：模型没有返回合法 JSON"
            ) from exc

        if not isinstance(arguments, dict):
            raise ValueError(
                "工具参数适配失败：返回结果必须是 JSON 对象"
            )

        # --------------------------------------------------
        # 关键步骤：
        # 在 Pydantic 校验之前清理可选字段中的 None。
        # --------------------------------------------------

        arguments = self._remove_null_optional_arguments(
            arguments,
            tool,
        )

        # --------------------------------------------------
        # 使用工具自身 Schema 进行最终校验。
        # 必填字段缺失、类型错误、未知字段等仍然会报错。
        # --------------------------------------------------

        tool.validate_input(arguments)

        logger.info(
            "工具参数适配成功: tool=%s",
            tool.name,
        )

        return arguments


# 全局参数适配器
tool_argument_resolver = ToolArgumentResolver(
    llm_client=deepseek_client
)
