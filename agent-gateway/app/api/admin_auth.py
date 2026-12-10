"""可选的管理端 Bearer Token 鉴权。"""

import secrets

from fastapi import Header, HTTPException, status

from app.core.config import settings


def admin_auth_enabled() -> bool:
    return bool(settings.ADMIN_API_TOKEN.strip())


async def require_admin_access(
    authorization: str | None = Header(default=None),
) -> None:
    """配置 ADMIN_API_TOKEN 后校验管理接口，空配置保持开发兼容。"""

    configured_token = settings.ADMIN_API_TOKEN.strip()

    if not configured_token:
        return

    scheme, _, supplied_token = (authorization or "").partition(" ")
    authenticated = (
        scheme.casefold() == "bearer"
        and bool(supplied_token)
        and secrets.compare_digest(
            supplied_token.strip(),
            configured_token,
        )
    )

    if not authenticated:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="管理端访问凭证无效",
            headers={"WWW-Authenticate": "Bearer"},
        )
