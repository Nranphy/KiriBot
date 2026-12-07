"""管理 API、Instance 内部 API 与 Bot 指令的认证和权限依赖"""

import secrets
from typing import Annotated

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from nonebot.adapters import Event
from nonebot.adapters.onebot.v11 import Event as OneBotEvent
from nonebot.adapters.onebot.v11 import GroupMessageEvent as OneBotGroupMessageEvent
from nonebot.adapters.satori.event import Event as SatoriEvent

from kiribot.clients.database import get_database_client
from kiribot.infra.config import Settings, get_settings
from kiribot.models.users import ChatPlatform
from kiribot.services.internal_auth import (
    InternalAuthService,
    get_internal_auth_service,
)
from kiribot.services.permissions import PermissionDeniedError, get_permission_service

bearer = HTTPBearer(auto_error=False)


async def require_admin_token(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> None:
    """用于管理 API：校验管理 Token，未配置时返回 503，无效时返回 401"""
    if not settings.admin_token.strip():
        raise HTTPException(503, "尚未配置管理 Token")
    if credentials is None or not secrets.compare_digest(
        credentials.credentials.encode(), settings.admin_token.encode()
    ):
        raise HTTPException(
            401, "管理 Token 无效", headers={"WWW-Authenticate": "Bearer"}
        )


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


async def depend_superadmin(event: Event) -> None:
    """用于 Bot 管理指令：检查超级管理员权限，拒绝时回复权限不足并结束处理"""
    # 延迟加载 Bot 消息组件，使 API 依赖可在 NoneBot 初始化前导入。
    from nonebot_plugin_alconna import UniMessage

    platform, open_group_id, open_channel_id = _event_context(event)
    if platform is None:
        await UniMessage.text('权限不足').finish()
        return
    try:
        async with get_database_client().transaction() as session:
            await get_permission_service().require_superadmin(
                session,
                platform=platform,
                open_user_id=event.get_user_id(),
                open_group_id=open_group_id,
                open_channel_id=open_channel_id,
            )
    except PermissionDeniedError:
        await UniMessage.text('权限不足').finish()


def _event_context(
    event: Event,
) -> tuple[ChatPlatform | None, str | None, str | None]:
    """从聊天事件提取平台、群组和频道身份"""
    if isinstance(event, OneBotGroupMessageEvent):
        return ChatPlatform.QQ, str(event.group_id), None
    if isinstance(event, OneBotEvent):
        return ChatPlatform.QQ, None, None
    if isinstance(event, SatoriEvent):
        try:
            platform = ChatPlatform(event.login.platform)
        except ValueError:
            return None, None, None
        open_group_id = event.guild.id if event.guild is not None else None
        return platform, open_group_id, None
    return None, None, None
