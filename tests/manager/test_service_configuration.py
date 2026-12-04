"""验证配置文件生成、启动失败边界和共享事务"""

from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from kiribot.clients.database import DatabaseClient, IdentityTable
from kiribot.controller.app import create_app
from kiribot.models.gateway import GatewayConfig
from kiribot.models.instances import InstancesConfig
from kiribot.models.permissions import PermissionType
from kiribot.models.users import ChatPlatform, UserObservation
from kiribot.services.gateway import GatewayService
from kiribot.services.instances import InstanceService, InvalidInstanceConfigError
from kiribot.services.permissions import PermissionService
from kiribot.services.users import UserService


@pytest.mark.parametrize(
    "service", [GatewayService, InstanceService, PermissionService]
)
@pytest.mark.parametrize(
    "content", [None, "{}", "", " \n", "{", "null", '{"unknown": 1}']
)
def test_configuration_files(service, content: str | None, tmp_path: Path) -> None:
    path = tmp_path / "nested" / "config.json"
    if content is not None:
        path.parent.mkdir()
        path.write_text(content)
    if content not in (None, "{}"):
        with pytest.raises(ValueError, match="config.json"):
            service._load_config(path)
        assert path.read_text() == content
    else:
        service._load_config(path)
        assert path.read_text().strip() == "{}"


def test_permission_config_is_validated_before_resources_start(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = tmp_path / "permissions.json"
    path.write_text("")
    monkeypatch.setenv("KIRIBOT_PERMISSIONS_CONFIG_PATH", str(path))
    monkeypatch.setattr("kiribot.controller.lifespan.check_playwright", AsyncMock())
    database = AsyncMock()
    monkeypatch.setattr(
        "kiribot.controller.lifespan.get_database_client", lambda: database
    )
    with pytest.raises(ValueError, match="permissions.json"), TestClient(create_app()):
        pass
    database.start.assert_not_awaited()


@pytest.mark.asyncio
async def test_auto_start_continues_and_manual_start_reports_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "instances" / "good").mkdir(parents=True)
    (tmp_path / "instances" / "bad_command").mkdir()
    config = InstancesConfig.model_validate(
        {
            "instances": {
                "bad_connection": {
                    "name": "bad",
                    "command": ["unused"],
                    "connection": "missing",
                },
                "bad_directory": {
                    "name": "bad",
                    "command": ["unused"],
                    "connection": "qq",
                },
                "bad_command": {
                    "name": "bad",
                    "command": ["broken"],
                    "connection": "qq",
                },
                "good": {"name": "good", "command": ["unused"], "connection": "qq"},
            }
        }
    )
    gateway = GatewayConfig.model_validate(
        {
            "external": {
                "qq": {"protocol": "onebot_v11", "mode": "reverse", "platform": "qq"}
            }
        }
    )
    process = AsyncMock()
    process.start.return_value.pid = 123
    process.start.return_value.returncode = None
    child = process.start.return_value

    async def start(command, directory, environment):
        if command == ["broken"]:
            raise ValueError("invalid command")
        return child

    process.start.side_effect = start
    service = InstanceService(
        config, gateway, "token", "127.0.0.1", 8000, process, lambda: 18080
    )
    assert len(service.list()) == 4
    try:
        await service.start()
        assert service.get("good").running
        assert not service.get("bad_connection").running
        assert not service.get("bad_directory").running
        assert not service.get("bad_command").running
        assert process.start.await_count == 2
        with pytest.raises(InvalidInstanceConfigError, match="不存在的 Gateway"):
            await service.start_instance("bad_connection")
    finally:
        await service.close()


@pytest.mark.asyncio
async def test_services_share_transaction_and_rollback() -> None:
    database = DatabaseClient("sqlite+aiosqlite:///:memory:")
    await database.start()
    users = UserService()
    permissions = PermissionService()
    try:
        with pytest.raises(RuntimeError, match="abort"):
            async with database.transaction() as session:
                await users.record(
                    session,
                    UserObservation(
                        platform=ChatPlatform.QQ,
                        open_user_id="123",
                        observed_at=datetime.now(UTC),
                    ),
                )
                await permissions.grant_identity(
                    session, ChatPlatform.QQ, "123", PermissionType.ADMIN
                )
                assert (
                    await permissions.get_identity_permission(
                        session, ChatPlatform.QQ, "123"
                    )
                    is PermissionType.ADMIN
                )
                raise RuntimeError("abort")
        async with database.sessions() as session:
            assert await session.get(IdentityTable, ("qq", "123")) is None
    finally:
        await database.close()
