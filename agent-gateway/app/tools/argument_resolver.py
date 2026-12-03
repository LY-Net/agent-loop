
"""
MCP 工具参数适配器。

将 Intent Engine 提取的通用参数转换为具体 MCP 工具所需的参数。
最终参数必须通过工具自身的 Pydantic Schema 校验。
"""

import json
import logging
import re
from typing import Any

from app.llm.client import LLMClient
from app.llm.deepseek import deepseek_client
from app.tools.schemas import ToolDefinition


logger = logging.getLogger(__name__)


class ToolArgumentResolver:
    def __init__(self, llm_client: LLMClient):
        self.llm_client = llm_client

    async def resolve(
        self,
        user_request: str,
        raw_arguments: dict[str, Any],
        tool: ToolDefinition,
    ) -> dict[str, Any]:
        """根据工具描述和 Schema 生成符合要求的参数。"""

        schema = tool.get_input_schema()

        messages = [
            {
                "role": "system",
                "content": (
                    "你是 MCP 工具参数适配器。"
                    "你的任务是把用户请求和通用业务参数转换为"
                    "目标工具要求的 JSON 参数。\n"
                    "规则：\n"
                    "1. 严格遵守提供的工具描述和 JSON Schema。\n"
                    "2. 只能输出 Schema 中定义的字段。\n"
                    "3. 不得编造用户未提供的信息。\n"
                    "4. 可以从用户原始请求中提取明确的实体。\n"
                    "5. 不要把业务意图、能力标签或账户上下文"
                    "作为工具参数，除非 Schema 明确要求。\n"
                    "6. 必须输出合法 JSON 对象，不要输出 Markdown。\n"
                    "7. 缺少必要参数时，不要猜测，返回空缺字段，"
                    "让后续校验明确报错。"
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
                ),
            },
        ]

        response = await self.llm_client.chat(
            messages=messages,
            temperature=0,
            max_tokens=1000,
        )

        content = response.content.strip()
        content = re.sub(
            r"^```(?:json)?\s*",
            "",
            content,
            flags=re.IGNORECASE,
        )
        content = re.sub(r"\s*```$", "", content)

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

        # 使用工具自己的 Schema 做最终校验。
        tool.validate_input(arguments)

        logger.info(
            "MCP 参数适配成功: tool=%s",
            tool.name,
        )

        return arguments


tool_argument_resolver = ToolArgumentResolver(
    llm_client=deepseek_client
)
