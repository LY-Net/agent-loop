
"""
MCP Credential Resolver Test

验证：
1. 环境变量凭证读取。
2. 不存在的凭证报错。
3. 不支持的凭证引用格式报错。
4. 空引用允许无认证连接。
"""

import os
import unittest
from unittest.mock import patch

from app.tools.providers.credentials import CredentialResolver


class CredentialResolverTest(unittest.TestCase):

    def setUp(self):
        self.resolver = CredentialResolver()

    def test_resolve_environment_variable(self):
        with patch.dict(
            os.environ,
            {"TEST_MCP_API_KEY": "test-secret"},
        ):
            result = self.resolver.resolve(
                "env:TEST_MCP_API_KEY"
            )

        assert result == "test-secret"
        print("[PASS] 环境变量凭证读取成功")

    def test_missing_credential(self):
        with patch.dict(
            os.environ,
            {},
            clear=True,
        ):
            with self.assertRaises(ValueError):
                self.resolver.resolve(
                    "env:NOT_EXIST_MCP_KEY"
                )

        print("[PASS] 缺失凭证检查成功")

    def test_invalid_reference(self):
        with self.assertRaises(ValueError):
            self.resolver.resolve(
                "plain-text-secret"
            )

        print("[PASS] 明文凭证引用拦截成功")

    def test_empty_reference(self):
        result = self.resolver.resolve(None)

        assert result is None
        print("[PASS] 无认证 Server 兼容成功")


if __name__ == "__main__":
    unittest.main(verbosity=2)
