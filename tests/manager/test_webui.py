"""验证统一 API 前缀和普通前端路由的挂载边界"""

from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from kiribot.controller.app import create_app


@pytest.mark.parametrize("token", ["", "test-admin-token"])
def test_frontend_and_api_routes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, token: str
) -> None:
    """静态文件不能覆盖 API，旧地址不再提供后端接口，健康检查公开"""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("KIRIBOT_ADMIN_TOKEN", token)
    monkeypatch.setattr("kiribot.controller.lifespan.check_playwright", AsyncMock())
    dist = tmp_path / "webui" / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "api").mkdir()
    (dist / "index.html").write_text("<html>KiriBot</html>", encoding="utf-8")
    (dist / "assets" / "app.js").write_text("console.log('KiriBot')", encoding="utf-8")
    (dist / "api" / "health").write_text("must not override API", encoding="utf-8")
    (dist / "api" / "missing").write_text("must not override API 404", encoding="utf-8")
    (tmp_path / "secret").write_text("hidden", encoding="utf-8")
    (dist / "outside").symlink_to(tmp_path / "secret")
    with TestClient(create_app()) as client:
        assert client.get("/").text == "<html>KiriBot</html>"
        assert client.head("/").status_code == 200
        assert client.get("/assets/app.js").status_code == 200
        for path in (
            "/unknown",
            "/assets/missing.js",
            "/outside",
            "/%2e%2e/%2e%2e/secret",
            "/health",
            "/api/missing",
        ):
            assert client.get(path).status_code == 404
        assert client.post("/assets/app.js").status_code == 405
        assert client.get("/api/health").json() == {"status": "ok"}
        assert client.post("/api/health").status_code == 405
        assert client.post("/api/manager/onebot/v11/http", json={}).status_code == 404
        assert client.get("/api/instances/list").status_code == 405
        assert client.post("/api/instances/list", json={}).status_code == (
            401 if token else 503
        )
        assert client.post("/instances/list", json={}).status_code in (404, 405)
        if token:
            client.headers["Authorization"] = f"Bearer {token}"
            assert client.post("/api/instances/list", json={}).status_code == 200
            assert (
                client.post(
                    "/api/instances/status", json={"instance_id": "missing"}
                ).status_code
                == 404
            )
        for path in (
            "/unknown",
            "/api/unknown",
            "/api/manager/onebot/v11/ws",
            "/gateway/external/qq/onebot/v11/ws",
        ):
            with pytest.raises(WebSocketDisconnect), client.websocket_connect(path):
                pass
