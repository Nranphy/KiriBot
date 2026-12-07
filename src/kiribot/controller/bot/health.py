"""公开的 Bot 健康命令"""

from nonebot_plugin_alconna import Alconna, UniMessage, on_alconna

health_command = on_alconna(Alconna('health'), use_cmd_start=True)


@health_command.handle()
async def handle_health() -> None:
    """响应所有用户的 Bot 健康命令，不要求管理员权限"""
    await UniMessage.text('KiriBot Manager 运行正常').finish()
