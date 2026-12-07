
"""
Tool Result Normalizer

统一不同工具提供方的执行结果格式。

设计原则：
1. 不依赖具体 MCP Server。
2. 不识别任何业务专属字段。
3. 通过 provider_type 明确区分 MCP 协议响应和普通业务数据。
4. Builtin / Remote 结果默认完整保留，不擅自拆解业务字段。
5. MCP 结果支持结构化数据、JSON 文本、混合文本和非文本内容。
6. 保留原始内容块，避免丢失图片、资源等信息。
7. 工具执行失败时仍然保留完整错误信息。

统一输出结构：

{
    "success": bool,
    "data": Any,
    "content": list,
    "text": list,
    "parsed_content": list,
    "is_error": bool
}
"""

import json
import re
from typing import Any


class ToolResultNormalizer:
    """工具执行结果标准化器。"""

    # --------------------------------------------------------
    # 1. JSON 提取
    # --------------------------------------------------------

    @staticmethod
    def _parse_json_values(text: str) -> list[Any]:
        """
        从文本中提取 JSON 数据。

        支持：
        1. 完整 JSON 对象。
        2. 完整 JSON 数组。
        3. Markdown JSON 代码块。
        4. 普通文本中嵌入的 JSON 对象或数组。

        注意：
        - 不修改原始文本。
        - 解析失败不影响工具结果。
        - 使用 JSONDecoder 避免简单正则表达式
          无法正确处理嵌套 JSON 的问题。
        """

        if not isinstance(text, str):
            return []

        content = text.strip()

        if not content:
            return []

        # 1. 尝试将整个文本作为 JSON 解析。
        try:
            return [json.loads(content)]
        except json.JSONDecodeError:
            pass

        decoder = json.JSONDecoder()
        parsed_values: list[Any] = []

        # 2. 从文本中扫描 JSON 对象和数组。
        index = 0
        text_length = len(content)

        while index < text_length:

            current_char = content[index]

            if current_char not in ("{", "["):
                index += 1
                continue

            try:
                value, end_index = decoder.raw_decode(
                    content,
                    index,
                )

                parsed_values.append(value)

                # 跳过已经解析成功的完整 JSON。
                index = end_index

            except json.JSONDecodeError:
                index += 1

        # 3. 去重，避免同一段 JSON 被重复提取。
        unique_values = []
        seen = set()

        for value in parsed_values:

            try:
                fingerprint = json.dumps(
                    value,
                    ensure_ascii=False,
                    sort_keys=True,
                    default=str,
                )
            except (TypeError, ValueError):
                unique_values.append(value)
                continue

            if fingerprint in seen:
                continue

            seen.add(fingerprint)
            unique_values.append(value)

        return unique_values

    # --------------------------------------------------------
    # 2. MCP 内容块标准化
    # --------------------------------------------------------

    @classmethod
    def _normalize_mcp_content(
        cls,
        content: Any,
    ) -> tuple[list[dict], list[str], list[Any]]:
        """
        标准化 MCP content 内容块。

        MCP content 可能包含：
        - text
        - image
        - audio
        - resource
        - 其他扩展内容块

        不认识的内容类型也必须原样保留。

        返回：
        - normalized_content：标准化后的原始内容块
        - text_items：提取出的文本
        - parsed_items：从文本中提取的 JSON
        """

        if content is None:
            return [], [], []

        if isinstance(content, str):
            content = [
                {
                    "type": "text",
                    "text": content,
                }
            ]

        elif isinstance(content, dict):
            content = [content]

        elif not isinstance(content, list):
            return (
                [
                    {
                        "type": "unknown",
                        "value": content,
                    }
                ],
                [],
                [],
            )

        normalized_content = []
        text_items = []
        parsed_items = []

        for item in content:

            # 统一将内容块转换为字典。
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

            # 只解析文本块。
            if block_type == "text":

                text_value = block.get("text")

                if isinstance(text_value, str):

                    text_items.append(text_value)

                    parsed_items.extend(
                        cls._parse_json_values(text_value)
                    )

            # 不管是否识别，都保留原始内容块。
            normalized_content.append(block)

        return (
            normalized_content,
            text_items,
            parsed_items,
        )

    # --------------------------------------------------------
    # 3. MCP 响应标准化
    # --------------------------------------------------------

    @classmethod
    def _normalize_mcp_result(
        cls,
        result: dict[str, Any],
    ) -> dict[str, Any]:
        """
        标准化 MCP Provider 返回的协议响应。

        MCP Provider 的结果结构：

        {
            "success": bool,
            "structured_content": Any,
            "content": list,
            "is_error": bool
        }

        不根据具体工具名称或业务字段判断结果。
        """

        # 兼容 MCP SDK 的两种字段命名。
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

        (
            normalized_content,
            text_items,
            parsed_items,
        ) = cls._normalize_mcp_content(content)

        # 确定统一 data。
        #
        # 必须使用 is not None 判断，
        # 因为空字典和空数组也是有效的结构化结果。
        if structured_content is not None:

            data = structured_content

        elif len(parsed_items) == 1:

            data = parsed_items[0]

        elif len(parsed_items) > 1:

            data = parsed_items

        else:

            # 纯文本或非文本内容：
            # 不猜测业务含义，保留在 content / text 中。
            data = None

        return {
            "success": success,
            "data": data,
            "content": normalized_content,
            "text": text_items,
            "parsed_content": parsed_items,
            "is_error": is_error,
        }

    # --------------------------------------------------------
    # 4. 普通工具结果标准化
    # --------------------------------------------------------

    @staticmethod
    def _normalize_regular_result(
        result: Any,
    ) -> dict[str, Any]:
        """
        标准化 Builtin / Remote 普通工具结果。

        普通工具返回的字典可能就是业务数据。

        例如：

        {
            "content": {
                "items": [],
                "total": 10
            }
        }

        这里不能因为存在 content 字段，
        就将其误认为 MCP 协议内容块。

        因此普通工具结果整体保留在 data 中。
        """

        success = True
        is_error = False

        if isinstance(result, dict):

            # 兼容普通工具明确返回的执行状态。
            if isinstance(result.get("success"), bool):
                success = result["success"]

            if isinstance(result.get("is_error"), bool):
                is_error = result["is_error"]

            if is_error:
                success = False

        return {
            "success": success,
            "data": result,
            "content": [],
            "text": [],
            "parsed_content": [],
            "is_error": is_error,
        }

    # --------------------------------------------------------
    # 5. 对外统一入口
    # --------------------------------------------------------

    @classmethod
    def normalize(
        cls,
        result: Any,
        provider_type: str | None = None,
    ) -> dict[str, Any]:
        """
        将不同工具提供方的执行结果转换为统一结构。

        参数：
        - result：工具原始返回值。
        - provider_type：工具提供方类型。

        provider_type:
        - mcp：按 MCP 协议响应解析。
        - builtin：作为普通业务数据保留。
        - remote：作为普通业务数据保留。
        - None：默认按普通业务数据处理。

        注意：
        不能仅凭 content、success 等字段猜测
        结果是否属于 MCP 协议响应。
        """

        if provider_type == "mcp" and isinstance(result, dict):
            return cls._normalize_mcp_result(result)

        return cls._normalize_regular_result(result)


# 全局无状态标准化器
tool_result_normalizer = ToolResultNormalizer()
