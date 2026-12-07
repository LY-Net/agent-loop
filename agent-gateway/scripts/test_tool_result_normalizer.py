
"""
Tool Result Normalizer 单元测试。

覆盖：
1. MCP 结构化结果。
2. MCP JSON 文本。
3. MCP 混合文本和 JSON。
4. MCP 多个 JSON 内容块。
5. MCP 普通文本。
6. Builtin 普通业务字典。
7. 业务字段 content 与 MCP content 的区分。
8. 空结构化数据。
9. 工具错误结果。
10. 非文本内容块保留。
11. Remote 普通结果。
"""

import unittest

from app.tools.result_normalizer import ToolResultNormalizer


class ToolResultNormalizerTest(unittest.TestCase):

    def setUp(self):
        self.normalizer = ToolResultNormalizer()

    # --------------------------------------------------------
    # MCP 结果
    # --------------------------------------------------------

    def test_mcp_structured_content(self):

        result = self.normalizer.normalize(
            {
                "success": True,
                "structured_content": {
                    "items": [1, 2, 3],
                },
                "content": [],
                "is_error": False,
            },
            provider_type="mcp",
        )

        self.assertTrue(result["success"])
        self.assertEqual(
            result["data"]["items"],
            [1, 2, 3],
        )

    def test_mcp_empty_structured_content(self):

        result = self.normalizer.normalize(
            {
                "success": True,
                "structured_content": {},
                "content": [],
                "is_error": False,
            },
            provider_type="mcp",
        )

        self.assertTrue(result["success"])
        self.assertEqual(result["data"], {})

    def test_mcp_json_text(self):

        result = self.normalizer.normalize(
            {
                "success": True,
                "content": [
                    {
                        "type": "text",
                        "text": '{"name": "example", "count": 3}',
                    }
                ],
            },
            provider_type="mcp",
        )

        self.assertTrue(result["success"])
        self.assertEqual(
            result["data"]["name"],
            "example",
        )
        self.assertEqual(
            result["data"]["count"],
            3,
        )

    def test_mcp_markdown_json(self):

        result = self.normalizer.normalize(
            {
                "content": [
                    {
                        "type": "text",
                        "text": (
                            "查询结果如下：\n"
                            "```json\n"
                            '{"total": 10}\n'
                            "```\n"
                        ),
                    }
                ],
            },
            provider_type="mcp",
        )

        self.assertEqual(
            result["data"],
            {"total": 10},
        )

    def test_mcp_mixed_text_and_json(self):

        result = self.normalizer.normalize(
            {
                "content": [
                    {
                        "type": "text",
                        "text": (
                            "查询成功，以下是结果："
                            '{"total": 10, "count": 3}'
                            "，请继续分析。"
                        ),
                    }
                ],
            },
            provider_type="mcp",
        )

        self.assertEqual(
            result["data"],
            {
                "total": 10,
                "count": 3,
            },
        )

        self.assertEqual(
            len(result["text"]),
            1,
        )

        self.assertEqual(
            len(result["parsed_content"]),
            1,
        )

    def test_mcp_multiple_json_blocks(self):

        result = self.normalizer.normalize(
            {
                "content": [
                    {
                        "type": "text",
                        "text": '{"id": 1}',
                    },
                    {
                        "type": "text",
                        "text": '{"id": 2}',
                    },
                ],
            },
            provider_type="mcp",
        )

        self.assertEqual(
            len(result["parsed_content"]),
            2,
        )

        self.assertEqual(
            result["data"],
            [
                {"id": 1},
                {"id": 2},
            ],
        )

    def test_mcp_plain_text(self):

        result = self.normalizer.normalize(
            {
                "success": True,
                "content": [
                    {
                        "type": "text",
                        "text": "This is a plain text response.",
                    }
                ],
            },
            provider_type="mcp",
        )

        self.assertTrue(result["success"])
        self.assertIsNone(result["data"])

        self.assertEqual(
            result["text"],
            ["This is a plain text response."],
        )

    def test_mcp_error_result(self):

        error_text = "Tool execution failed"

        result = self.normalizer.normalize(
            {
                "success": False,
                "is_error": True,
                "content": [
                    {
                        "type": "text",
                        "text": error_text,
                    }
                ],
            },
            provider_type="mcp",
        )

        self.assertFalse(result["success"])
        self.assertTrue(result["is_error"])

        self.assertEqual(
            result["text"],
            [error_text],
        )

        self.assertEqual(
            result["content"][0]["text"],
            error_text,
        )

    def test_mcp_camel_case_fields(self):

        result = self.normalizer.normalize(
            {
                "success": True,
                "structuredContent": {
                    "value": 100,
                },
                "isError": False,
                "content": [],
            },
            provider_type="mcp",
        )

        self.assertTrue(result["success"])
        self.assertEqual(
            result["data"],
            {"value": 100},
        )

    def test_mcp_preserve_non_text_content(self):

        image_block = {
            "type": "image",
            "data": "base64-data",
            "mimeType": "image/png",
        }

        result = self.normalizer.normalize(
            {
                "content": [image_block],
            },
            provider_type="mcp",
        )

        self.assertEqual(
            result["content"][0],
            image_block,
        )

    # --------------------------------------------------------
    # Builtin / Remote 结果
    # --------------------------------------------------------

    def test_builtin_dictionary(self):

        business_data = {
            "total": 100,
            "currency": "USD",
        }

        result = self.normalizer.normalize(
            business_data,
            provider_type="builtin",
        )

        self.assertTrue(result["success"])
        self.assertEqual(
            result["data"],
            business_data,
        )

    def test_builtin_content_field_is_business_data(self):

        business_data = {
            "success": True,
            "content": {
                "items": [],
                "total": 10,
            },
        }

        result = self.normalizer.normalize(
            business_data,
            provider_type="builtin",
        )

        self.assertEqual(
            result["data"],
            business_data,
        )

        self.assertEqual(
            result["content"],
            [],
        )

        self.assertEqual(
            result["data"]["content"]["total"],
            10,
        )

    def test_remote_dictionary(self):

        business_data = {
            "content": "普通业务字段",
            "status": "completed",
        }

        result = self.normalizer.normalize(
            business_data,
            provider_type="remote",
        )

        self.assertEqual(
            result["data"],
            business_data,
        )

    def test_non_dictionary_result(self):

        result = self.normalizer.normalize(
            "hello",
            provider_type="builtin",
        )

        self.assertTrue(result["success"])
        self.assertEqual(
            result["data"],
            "hello",
        )

    def test_default_provider_preserves_dictionary(self):

        business_data = {
            "content": {
                "name": "example",
            }
        }

        result = self.normalizer.normalize(
            business_data
        )

        self.assertEqual(
            result["data"],
            business_data,
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
