
"""
Tool Result Normalizer

统一不同工具提供方的执行结果格式。

设计原则：
1. 不依赖具体 MCP Server。
2. 不识别任何业务专属字段。
3. 兼容结构化数据、JSON 文本和普通文本。
4. 保留原始内容块，避免丢失图片、资源等信息。
5. Builtin、MCP、Remote 工具统一输出格式。
"""

import json
import re
from typing import Any


class ToolResultNormalizer:
    """工具执行结果标准化器。"""

    @staticmethod
    def _parse_json_text(text: str) -> Any | None:
        """
        尝试将文本解析为 JSON。

        支持普通 JSON 和 Markdown JSON 代码块。
        解析失败返回 None，不影响原始文本保留。
        """

        if not isinstance(text, str):
            return None

        content = text.strip()

        if not content:
            return None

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
            return json.loads(content)
        except json.JSONDecodeError:
            return None

    @classmethod
    def _normalize_content(
        cls,
        content: Any,
    ) -> tuple[list[dict], list[str], list[Any]]:
        """
        标准化内容块。

        返回：
        - normalized_content：保留原始内容块
        - text_items：提取出的文本
        - parsed_items：成功解析出的 JSON
        """

        if content is None:
            return [], [], []

        if isinstance(content, str):
            content = [{"type": "text", "text": content}]

        elif isinstance(content, dict):
            content = [content]

        elif not isinstance(content, list):
            return (
                [{"type": "unknown", "value": content}],
                [],
                [],
            )

        normalized_content = []
        text_items = []
        parsed_items = []

        for item in content:

            if isinstance(item, dict):
                block = dict(item)

            elif isinstance(item, str):
                block = {
                    "type": "text",
                    "text": item,
                }

            else:
                block = {
                    "type": "unknown",
                    "value": item,
                }

            block_type = block.get("type")

            if block_type == "text":

                text_value = block.get("text")

                if isinstance(text_value, str):
                    text_items.append(text_value)

                    parsed = cls._parse_json_text(
                        text_value
                    )

                    if parsed is not None:
                        parsed_items.append(parsed)

            normalized_content.append(block)

        return (
            normalized_content,
            text_items,
            parsed_items,
        )

    @classmethod
    def normalize(
        cls,
        result: Any,
    ) -> dict[str, Any]:
        """
        将任意工具执行结果转换为统一结构。

        这里只处理结果格式，不处理业务语义。
        """

        # --------------------------------------------------
        # 1. 非字典结果
        # --------------------------------------------------

        if not isinstance(result, dict):
            return {
                "success": True,
                "data": result,
                "content": [],
                "text": [],
                "parsed_content": [],
                "is_error": False,
            }

        # --------------------------------------------------
        # 2. 识别标准工具响应中的结构化数据
        # --------------------------------------------------

        structured_content = result.get(
            "structured_content"
        )

        if structured_content is None:
            structured_content = result.get(
                "structuredContent"
            )

        content = result.get("content")

        is_error = bool(
            result.get(
                "is_error",
                result.get("isError", False),
            )
        )

        success = (
            result.get("success") is not False
            and not is_error
        )

        # --------------------------------------------------
        # 3. 标准化内容块
        # --------------------------------------------------

        (
            normalized_content,
            text_items,
            parsed_items,
        ) = cls._normalize_content(content)

        # --------------------------------------------------
        # 4. 确定统一 data
        # --------------------------------------------------

        if structured_content is not None:
            data = structured_content

        elif len(parsed_items) == 1:
            data = parsed_items[0]

        elif len(parsed_items) > 1:
            data = parsed_items

        elif content is not None:
            data = None

        else:
            # 普通 Builtin / Remote 工具结果。
            # 不猜测内部字段含义，整体保留。
            data = result

        # --------------------------------------------------
        # 5. 输出统一格式
        # --------------------------------------------------

        return {
            "success": success,
            "data": data,
            "content": normalized_content,
            "text": text_items,
            "parsed_content": parsed_items,
            "is_error": is_error,
        }


# 全局无状态标准化器
tool_result_normalizer = ToolResultNormalizer()
