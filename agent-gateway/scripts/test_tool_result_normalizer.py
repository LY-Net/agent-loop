
"""
Tool Result Normalizer 单元测试。

测试不同工具提供方可能返回的结果格式，
确保统一标准化逻辑不依赖任何具体业务。
"""

import unittest

from app.tools.result_normalizer import ToolResultNormalizer


class ToolResultNormalizerTest(unittest.TestCase):

    def setUp(self):
        self.normalizer = ToolResultNormalizer()

    def test_structured_content(self):
        result = self.normalizer.normalize({
            "success": True,
            "structured_content": {
                "items": [1, 2, 3],
            },
            "content": [],
            "is_error": False,
        })

        self.assertTrue(result["success"])
        self.assertEqual(
            result["data"]["items"],
            [1, 2, 3],
        )

    def test_json_text(self):
        result = self.normalizer.normalize({
            "success": True,
            "content": [
                {
                    "type": "text",
                    "text": '{"name": "example", "count": 3}',
                }
            ],
        })

        self.assertTrue(result["success"])
        self.assertEqual(
            result["data"]["name"],
            "example",
        )
        self.assertEqual(
            result["data"]["count"],
            3,
        )

    def test_plain_text(self):
        result = self.normalizer.normalize({
            "success": True,
            "content": [
                {
                    "type": "text",
                    "text": "This is a plain text response.",
                }
            ],
        })

        self.assertTrue(result["success"])
        self.assertIsNone(result["data"])
        self.assertEqual(
            result["text"],
            ["This is a plain text response."],
        )

    def test_multiple_json_blocks(self):
        result = self.normalizer.normalize({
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
        })

        self.assertEqual(
            len(result["parsed_content"]),
            2,
        )
        self.assertEqual(
            result["data"],
            [{"id": 1}, {"id": 2}],
        )

    def test_builtin_dictionary(self):
        result = self.normalizer.normalize({
            "total": 100,
            "currency": "USD",
        })

        self.assertTrue(result["success"])
        self.assertEqual(
            result["data"]["total"],
            100,
        )

    def test_non_dictionary_result(self):
        result = self.normalizer.normalize("hello")

        self.assertTrue(result["success"])
        self.assertEqual(result["data"], "hello")

    def test_error_result(self):
        result = self.normalizer.normalize({
            "success": False,
            "is_error": True,
            "content": [
                {
                    "type": "text",
                    "text": "Tool execution failed",
                }
            ],
        })

        self.assertFalse(result["success"])
        self.assertTrue(result["is_error"])

    def test_preserve_non_text_content(self):
        image_block = {
            "type": "image",
            "data": "base64-data",
            "mimeType": "image/png",
        }

        result = self.normalizer.normalize({
            "content": [image_block],
        })

        self.assertEqual(
            result["content"][0]["type"],
            "image",
        )
        self.assertEqual(
            result["content"][0]["data"],
            "base64-data",
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
