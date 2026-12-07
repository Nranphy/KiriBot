"""验证配置优先级与应用启动边界"""

from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from kiribot.controller.app import create_app
from kiribot.infra.config import Settings
from kiribot.services.gateway import get_gateway_service
from kiribot.services.users import get_user_recorder


def test_environment_overrides_dotenv(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("KIRIBOT_PORT=8123\n", encoding="utf-8")
    monkeypatch.delenv("KIRIBOT_PORT", raising=False)
    assert Settings().port == 8123
    monkeypatch.setenv("KIRIBOT_PORT", "8124")
    assert Settings().port == 8124


def test_database_url_can_be_configured(monkeypatch: pytest.MonkeyPatch) -> None:
    database_url = "sqlite+aiosqlite:///custom/kiribot.db"
    monkeypatch.setenv("KIRIBOT_DATABASE_URL", database_url)

    assert Settings().database_url == database_url


def test_health_and_only_route(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    check = AsyncMock()
    monkeypatch.setattr("kiribot.controller.app.check_playwright", check)
    app = create_app()
    with TestClient(
        app, headers={"Authorization": "Bearer test-admin-token"}
    ) as client:
        assert client.get("/api/health").json() == {
            "status": "ok",
        }
        for path in ("/docs", "/redoc", "/openapi.json", "/"):
            assert client.get(path).status_code == 404
    check.assert_awaited_once_with()


def test_missing_browser_allows_startup(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "kiribot.infra.playwright._check_chromium",
        AsyncMock(side_effect=RuntimeError("browser unavailable")),
    )
    with TestClient(
        create_app(), headers={"Authorization": "Bearer test-admin-token"}
    ) as client:
        assert client.get("/api/health").status_code == 200


def test_database_failure_blocks_startup_and_releases_resources(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("kiribot.controller.app.check_playwright", AsyncMock())
    database = AsyncMock()
    database.start.side_effect = RuntimeError("database unavailable")
    monkeypatch.setattr(
        "kiribot.controller.app.get_database_client",
        lambda: database,
    )
    gateway = get_gateway_service()
    gateway.start = AsyncMock()  # type: ignore[method-assign]
    recorder = get_user_recorder()
    recorder.start = AsyncMock()  # type: ignore[method-assign]

    with (
        pytest.raises(RuntimeError, match="database unavailable"),
        TestClient(create_app()),
    ):
        pass

    database.start.assert_awaited_once()
    database.close.assert_awaited_once()
    recorder.start.assert_not_awaited()
    gateway.start.assert_not_awaited()


def test_create_app_does_not_initialize_bot() -> None:
    """在全新进程中验证创建 API 应用不会导入 Bot 指令或初始化 Driver"""
    import subprocess
    import sys

    subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "import sys, nonebot; "
                "from kiribot.controller.app import create_app; "
                "create_app(); "
                "assert nonebot._driver is None; "
                "assert 'kiribot.controller.bot' not in sys.modules; "
                "assert 'nonebot_plugin_alconna' not in sys.modules"
            ),
        ],
        check=True,
        capture_output=True,
        text=True,
    )


@pytest.mark.asyncio
async def test_bot_initialization_failure_closes_started_services(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Bot 初始化发生在服务启动后，失败时仍逆序关闭全部服务"""
    from kiribot.controller import app as application

    events: list[str] = []

    class Service:
        def __init__(self, name: str) -> None:
            self.name = name

        async def start(self) -> None:
            events.append(f"start:{self.name}")

        async def close(self) -> None:
            events.append(f"close:{self.name}")

    names = [
        "get_internal_auth_service",
        "get_database_client",
        "get_user_service",
        "get_permission_service",
        "get_user_recorder",
        "get_gateway_service",
        "get_instance_service",
        "get_template_service",
    ]
    for name in names:
        service = Service(name)
        monkeypatch.setattr(application, name, lambda service=service: service)
    monkeypatch.setattr(application, "check_playwright", AsyncMock())

    def fail() -> None:
        assert events == [f"start:{name}" for name in names]
        raise RuntimeError("bot initialization failed")

    monkeypatch.setattr(application, "initialize_nonebot", fail)
    app = create_app()
    with pytest.raises(RuntimeError, match="bot initialization failed"):
        async with app.router.lifespan_context(app):
            pytest.fail("初始化失败后不应进入服务阶段")
    assert events == [f"start:{name}" for name in names] + [
        f"close:{name}" for name in reversed(names)
    ]
