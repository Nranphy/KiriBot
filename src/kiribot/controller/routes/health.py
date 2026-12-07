"""公开的 HTTP 健康接口与 Bot 健康命令"""

from typing import Literal

from fastapi import APIRouter
from nonebot_plugin_alconna import Alconna, UniMessage, on_alconna
from pydantic import BaseModel

router = APIRouter()


class HealthResponse(BaseModel):
    """Manager 健康状态"""

    status: Literal['ok'] = 'ok'


@router.get('/health', response_model=HealthResponse)
async def health() -> HealthResponse:
    """返回 HTTP 服务可响应状态，不检查外部连接和实例状态"""
    return HealthResponse()


health_command = on_alconna(Alconna('health'), use_cmd_start=True)


@health_command.handle()
async def handle_health() -> None:
    """响应所有用户的 Bot 健康命令，不要求管理员权限"""
    await UniMessage.text('KiriBot Manager 运行正常').finish()
