"""Bot 管理指令的权限依赖"""

from nonebot.adapters import Event
from nonebot.adapters.onebot.v11 import Event as OneBotEvent
from nonebot.adapters.onebot.v11 import GroupMessageEvent as OneBotGroupMessageEvent
from nonebot.adapters.satori.event import Event as SatoriEvent
from nonebot_plugin_alconna import UniMessage

from kiribot.clients.database import get_database_client
from kiribot.models.users import ChatPlatform
from kiribot.services.permissions import PermissionDeniedError, get_permission_service


async def depend_superadmin(event: Event) -> None:
    """用于 Bot 管理指令：检查超级管理员权限，拒绝时回复权限不足并结束处理"""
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
