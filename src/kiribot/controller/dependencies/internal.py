"""Instance 运行期身份认证"""

from typing import Annotated

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials

from kiribot.controller.dependencies.auth import bearer
from kiribot.services.internal_auth import (
    InternalAuthService,
    get_internal_auth_service,
)


async def require_instance(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    auth: Annotated[InternalAuthService, Depends(get_internal_auth_service)],
) -> str:
    identity = auth.authenticate(credentials.credentials) if credentials else None
    if identity is None or identity.kind != 'instance':
        raise HTTPException(
            401, "Instance Token 无效", headers={"WWW-Authenticate": "Bearer"}
        )
    return identity.subject_id


InstanceIdentity = Annotated[str, Depends(require_instance)]
