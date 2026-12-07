"""用户权限 HTTP API"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from kiribot.controller.api.dependencies.database import TransactionSession
from kiribot.models.permissions import (
    IdentityPermissions,
    PermissionRecord,
    PermissionType,
)
from kiribot.models.users import ChatPlatform
from kiribot.services.permissions import (
    GroupNotFoundError,
    InvalidPermissionScopeError,
    PermissionService,
    UserNotFoundError,
    get_permission_service,
)

router = APIRouter()


class IdentityRequest(BaseModel):
    """按平台身份定位用户"""

    model_config = ConfigDict(extra='forbid')

    platform: ChatPlatform
    open_user_id: str = Field(min_length=1)


class PermissionRequest(IdentityRequest):
    """指定用户及操作的权限类型"""

    permission_type: PermissionType


class GrantPermissionRequest(PermissionRequest):
    """授予权限及可选的生效范围"""

    group_ids: set[int] | None = None
    expired_at: AwareDatetime | None = None


@router.post(
    '/permissions/list',
    response_model=IdentityPermissions,
)
async def get_identity_permissions(
    request: IdentityRequest,
    session: TransactionSession,
    service: Annotated[PermissionService, Depends(get_permission_service)],
) -> IdentityPermissions:
    try:
        return await service.list_identity_permissions(session, request.platform, request.open_user_id)
    except UserNotFoundError as error:
        raise HTTPException(status_code=404, detail='用户身份不存在') from error


@router.post(
    '/permissions/grant',
    response_model=PermissionRecord,
)
async def grant_identity_permission(
    request: GrantPermissionRequest,
    session: TransactionSession,
    service: Annotated[PermissionService, Depends(get_permission_service)],
) -> PermissionRecord:
    try:
        return await service.grant_identity(
            session,
            request.platform,
            request.open_user_id,
            request.permission_type,
            request.group_ids,
            request.expired_at,
        )
    except UserNotFoundError as error:
        raise HTTPException(status_code=404, detail='用户身份不存在') from error
    except GroupNotFoundError as error:
        raise HTTPException(status_code=404, detail='群聊不存在') from error
    except InvalidPermissionScopeError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.post(
    '/permissions/revoke',
    status_code=status.HTTP_204_NO_CONTENT,
)
async def revoke_identity_permission(
    request: PermissionRequest,
    session: TransactionSession,
    service: Annotated[PermissionService, Depends(get_permission_service)],
) -> Response:
    try:
        revoked = await service.revoke_identity(
            session,
            request.platform,
            request.open_user_id,
            request.permission_type,
        )
    except UserNotFoundError as error:
        raise HTTPException(status_code=404, detail='用户身份不存在') from error
    if not revoked:
        raise HTTPException(status_code=404, detail='权限记录不存在')
    return Response(status_code=status.HTTP_204_NO_CONTENT)
