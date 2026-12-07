"""管理 API 与 Instance 内部 API 的认证依赖"""

import secrets
from typing import Annotated

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from kiribot.infra.config import Settings, get_settings
from kiribot.services.internal_auth import (
    InternalAuthService,
    get_internal_auth_service,
)

bearer = HTTPBearer(auto_error=False)


async def require_admin_token(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> None:
    """用于管理 API：校验管理 Token，未配置时返回 503，无效时返回 401"""
    if not settings.admin_token.strip():
        raise HTTPException(503, '尚未配置管理 Token')
    if credentials is None or not secrets.compare_digest(
        credentials.credentials.encode(), settings.admin_token.encode()
    ):
        raise HTTPException(401, '管理 Token 无效', headers={'WWW-Authenticate': 'Bearer'})


async def require_instance(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    auth: Annotated[InternalAuthService, Depends(get_internal_auth_service)],
) -> str:
    """用于 Instance 内部 API：校验运行期 Token 并返回实例 ID，无效时返回 401"""
    identity = auth.authenticate(credentials.credentials) if credentials else None
    if identity is None or identity.kind != 'instance':
        raise HTTPException(401, 'Instance Token 无效', headers={'WWW-Authenticate': 'Bearer'})
    return identity.subject_id


InstanceIdentity = Annotated[str, Depends(require_instance)]
