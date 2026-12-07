"""验证健康命令公开访问，其他管理命令仍要求 SUPERADMIN"""

import json
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import AsyncMock

import nonebot
import pytest
from nonebot.adapters.onebot.v11 import Adapter, Bot, PrivateMessageEvent
from nonebot.message import handle_event

from kiribot.clients.database import get_database_client
from kiribot.controller.app import create_app
from kiribot.models.users import ChatPlatform, UserObservation
from kiribot.services.users import get_user_service


@pytest.mark.asyncio
async def test_public_health_and_protected_management_commands(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    permissions_path = tmp_path / "permissions.json"
    permissions_path.write_text(
        json.dumps({"superadmins": [{"platform": "qq", "open_user_id": "123456"}]}),
        encoding="utf-8",
    )
    monkeypatch.setenv("KIRIBOT_PERMISSIONS_CONFIG_PATH", str(permissions_path))
    monkeypatch.setattr("kiribot.controller.app.check_playwright", AsyncMock())
    app = create_app()
    async with app.router.lifespan_context(app):
        await _check_commands(monkeypatch)


async def _check_commands(monkeypatch: pytest.MonkeyPatch) -> None:
    """在真实应用生命周期中验证公开与受保护的 Bot 指令"""
    database = get_database_client()
    async with database.transaction() as session:
        await get_user_service().record(
            session,
            UserObservation(
                platform=ChatPlatform.QQ,
                open_user_id="654321",
                observed_at=datetime(2026, 1, 1, tzinfo=UTC),
            ),
        )
    send = AsyncMock(return_value={"message_id": 1})
    monkeypatch.setattr(Bot, "send", send)
    bot = Bot(nonebot.get_adapter(Adapter), "10000")
    commands = (
        ("/health", "KiriBot Manager 运行正常"),
        ("/instance", "请使用 instance list"),
        ("/instance list", "没有配置 Instance"),
        ("/instance status missing", "Instance 不存在"),
        ("/instance start missing", "Instance 不存在"),
        ("/instance stop missing", "Instance 不存在"),
        ("/instance restart missing", "Instance 不存在"),
        ("/permission grant qq 654321 ADMIN", "已授予 ADMIN"),
        ("/permission list qq 654321", "全局最终权限：ADMIN"),
        ("/permission revoke qq 654321 ADMIN", "已撤销 ADMIN"),
        ("/permission list qq 654321", "全局最终权限：USER"),
    )
    for message_id, (command, _) in enumerate(commands, start=1):
        for user_id in (999999, 123456):
            event = PrivateMessageEvent.model_validate(
                {
                    "time": 0,
                    "self_id": 10000,
                    "post_type": "message",
                    "message_type": "private",
                    "sub_type": "friend",
                    "message_id": message_id,
                    "user_id": user_id,
                    "message": command,
                    "raw_message": command,
                    "font": 0,
                    "sender": {"user_id": user_id},
                }
            )
            await handle_event(bot, event)
    assert send.await_count == len(commands) * 2
    calls = [str(call) for call in send.await_args_list]
    for index, (command, success_message) in enumerate(commands):
        if command == "/health":
            assert success_message in calls[index * 2]
        else:
            assert "权限不足" in calls[index * 2]
        assert success_message in calls[index * 2 + 1]
