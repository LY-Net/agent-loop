
"""
Credential Resolver

统一解析外部工具服务的认证凭证。

当前支持：
    env:ENVIRONMENT_VARIABLE_NAME

例如：
    env:OPENCITY_RECORD_API_KEY

安全原则：
1. Tool Server 数据库只存凭证引用。
2. 真实凭证保存在本地 .env 或系统环境变量。
3. 不记录、不打印真实凭证。
4. 环境变量优先级高于 .env 文件。
"""

import os
import re

from dotenv import load_dotenv


class CredentialResolver:
    """外部工具服务凭证解析器。"""

    ENV_REFERENCE_PATTERN = re.compile(
        r"^env:([A-Z][A-Z0-9_]*)$"
    )

    def __init__(self):
        # 不覆盖系统环境变量中已经存在的值。
        # .env 默认从当前 Gateway 工作目录读取。
        load_dotenv(override=False)

    def resolve(self, authentication_ref: str | None) -> str | None:
        """
        根据凭证引用解析真实凭证。

        authentication_ref 为空：
            表示该 MCP Server 不需要认证。

        authentication_ref = env:XXX：
            从环境变量 XXX 中读取凭证。
        """

        if not authentication_ref:
            return None

        match = self.ENV_REFERENCE_PATTERN.fullmatch(
            authentication_ref.strip()
        )

        if not match:
            raise ValueError(
                "不支持的 authentication_ref 格式，"
                "当前只支持 env:ENVIRONMENT_VARIABLE_NAME"
            )

        environment_name = match.group(1)

        credential = os.getenv(environment_name)

        if not credential or not credential.strip():
            raise ValueError(
                f"认证凭证未配置，请检查环境变量：{environment_name}"
            )

        return credential.strip()


# 全局解析器实例
credential_resolver = CredentialResolver()
