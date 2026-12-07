import asyncio
import os
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import cast
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from kiribot.clients.process import ProcessClient
from kiribot.controller.app import create_app
from kiribot.models.gateway import GatewayConfig
from kiribot.models.instances import InstancesConfig
from kiribot.services.instances import (
    InstanceAlreadyRunningError,
    InstanceNotRunningError,
    InstanceService,
    get_instance_service,
)


class FakeProcess:
    pid = 31415
    returncode: int | None = None


class FakeProcessClient(ProcessClient):
    def __init__(self) -> None:
        self.start_mock = AsyncMock(
            return_value=cast(asyncio.subprocess.Process, FakeProcess())
        )
        self.stop_mock = AsyncMock()

    async def start(
        self,
        command: Sequence[str],
        working_directory: Path,
        environment: Mapping[str, str],
    ) -> asyncio.subprocess.Process:
        return await self.start_mock(command, working_directory, environment)

    async def stop(
        self,
        process: asyncio.subprocess.Process,
        timeout: float = 10,
    ) -> None:
        await self.stop_mock(process, timeout)


@pytest.fixture(autouse=True)
def instance_workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)


def create_service(tmp_path: Path) -> tuple[InstanceService, FakeProcessClient]:
    (tmp_path / "instances" / "echo-instance").mkdir(parents=True)
    config = InstancesConfig.model_validate(
        {
            "instances": {
                "echo-instance": {
                    "name": "Echo Instance",
                    "command": ["uv", "run", "python", "src/main.py"],
                    "connection": "napcat-1",
                    "auto_start": False,
                    "env": {
                        "GATEWAY_URL": "{{{connection:onebot_v11,napcat-1,url}}}",
                        "GATEWAY_TOKEN": "{{{connection:onebot_v11,napcat-1,token}}}",
                        "PORT": "{{{instance:port}}}",
                        "MANAGER_URL": "{{{instance:manager_url}}}",
                        "MANAGER_TOKEN": "{{{instance:manager_token}}}",
                    },
                }
            }
        }
    )
    gateway_config = GatewayConfig.model_validate(
        {
            "external": {
                "napcat-1": {
                    "protocol": "onebot_v11",
                    "mode": "reverse",
                    "platform": "qq",
                }
            }
        }
    )
    process_client = FakeProcessClient()
    service = InstanceService(
        config,
        gateway_config,
        "runtime-secret",
        "0.0.0.0",
        8000,
        process_client,
        lambda: 18080,
    )
    return service, process_client


@pytest.mark.asyncio
async def test_manager_starts_instance_with_gateway_environment(tmp_path: Path) -> None:
    service, process_client = create_service(tmp_path)

    status = await service.start_instance("echo-instance")

    assert status.running
    assert status.pid == 31415
    process_client.start_mock.assert_awaited_once_with(
        ["uv", "run", "python", "src/main.py"],
        tmp_path / "instances" / "echo-instance",
        {
            **{k: v for k, v in os.environ.items() if k != "KIRIBOT_ADMIN_TOKEN"},
            "GATEWAY_URL": (
                "ws://127.0.0.1:8000/api/gateway/internal/"
                "echo-instance/napcat-1/onebot/v11/ws"
            ),
            "GATEWAY_TOKEN": "runtime-secret",
            "PORT": "18080",
            "MANAGER_URL": "http://127.0.0.1:8000",
            "MANAGER_TOKEN": service._tokens["echo-instance"],
        },
    )

    with pytest.raises(InstanceAlreadyRunningError):
        await service.start_instance("echo-instance")

    stopped = await service.stop_instance("echo-instance")
    assert not stopped.running
    process_client.stop_mock.assert_awaited_once()

    with pytest.raises(InstanceNotRunningError):
        await service.stop_instance("echo-instance")


@pytest.mark.asyncio
async def test_close_stops_managed_instances(tmp_path: Path) -> None:
    service, process_client = create_service(tmp_path)
    await service.start_instance("echo-instance")

    await service.close()

    process_client.stop_mock.assert_awaited_once()
    assert not service.get("echo-instance").running


@pytest.mark.asyncio
async def test_stopping_exited_instance_clears_credentials(tmp_path: Path) -> None:
    service, process_client = create_service(tmp_path)
    await service.start_instance("echo-instance")
    process = cast(FakeProcess, process_client.start_mock.return_value)
    process.returncode = 1
    with pytest.raises(InstanceNotRunningError):
        await service.stop_instance("echo-instance")
    assert "echo-instance" not in service._tokens
    process_client.stop_mock.assert_not_awaited()


@pytest.mark.asyncio
async def test_restart_running_instance(tmp_path: Path) -> None:
    service, process_client = create_service(tmp_path)
    await service.start_instance("echo-instance")

    status = await service.restart_instance("echo-instance")

    assert status.running
    assert process_client.start_mock.await_count == 2
    process_client.stop_mock.assert_awaited_once()


@pytest.mark.asyncio
async def test_restart_rejects_stopped_instance(tmp_path: Path) -> None:
    service, process_client = create_service(tmp_path)

    with pytest.raises(InstanceNotRunningError):
        await service.restart_instance("echo-instance")

    process_client.start_mock.assert_not_awaited()
    process_client.stop_mock.assert_not_awaited()


def test_instance_management_routes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("kiribot.controller.lifespan.check_playwright", AsyncMock())
    monkeypatch.setenv(
        "KIRIBOT_GATEWAY_CONFIG_PATH", str(tmp_path / "missing-gateway.json")
    )
    monkeypatch.setenv(
        "KIRIBOT_INSTANCES_CONFIG_PATH", str(tmp_path / "missing-instances.json")
    )

    with TestClient(
        create_app(), headers={"Authorization": "Bearer test-admin-token"}
    ) as client:
        assert client.post("/api/instances/list").json() == []
        response = client.post("/api/instances/start", json={"instance_id": "missing"})

    assert response.status_code == 404
    assert response.json() == {"detail": "Instance 不存在"}


def test_instance_status_and_lifecycle_routes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("kiribot.controller.lifespan.check_playwright", AsyncMock())
    service, process_client = create_service(tmp_path)
    app = create_app()
    app.dependency_overrides[get_instance_service] = lambda: service

    with TestClient(
        app, headers={"Authorization": "Bearer test-admin-token"}
    ) as client:
        body = {"instance_id": "echo-instance"}
        assert client.post("/api/instances/status", params=body).status_code == 422
        stopped = client.post("/api/instances/status", json=body)
        started = client.post("/api/instances/start", json=body)
        restarted = client.post("/api/instances/restart", json=body)
        stopped_again = client.post("/api/instances/stop", json=body)
        restart_stopped = client.post("/api/instances/restart", json=body)

    assert stopped.status_code == 200
    assert not stopped.json()["running"]
    assert started.json()["running"]
    assert restarted.json()["running"]
    assert not stopped_again.json()["running"]
    assert restart_stopped.status_code == 409
    assert restart_stopped.json() == {"detail": "Instance 未运行"}
    assert process_client.start_mock.await_count == 2


def test_environment_management(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("kiribot.controller.lifespan.check_playwright", AsyncMock())
    monkeypatch.setenv("KIRI_SOURCE", "manager")
    service, processes = create_service(tmp_path)
    path = tmp_path / "instances.json"
    path.write_text(service.config.model_dump_json(), encoding="utf-8")
    service.config_path = path
    app = create_app()
    app.dependency_overrides[get_instance_service] = lambda: service
    body = {"instance_id": "echo-instance"}
    env = {
        "KIRI_SOURCE": "override",
        "COPY": "{{{env:KIRI_SOURCE}}}",
        "CaseKey": "one",
        "CASEKEY": "two",
    }
    with TestClient(
        app, headers={"Authorization": "Bearer test-admin-token"}
    ) as client:

        def preview(method: str, *args: str):
            return client.post(
                "/api/instances/env/preview", json={**body, "method": method, "args": args}
            )

        assert preview("env", "KIRI_SOURCE").json() == {"value": "manager"}
        assert preview("env", "KIRIBOT_ADMIN_TOKEN").status_code == 422
        assert preview("instance", "port").json() == {
            "status": "generated_at_start",
            "value": None,
        }
        assert (
            client.post("/api/instances/env/update", json={**body, "env": env}).status_code
            == 200
        )
        assert client.post("/api/instances/env/get", json=body).json() == {
            **body,
            "env": env,
        }
        assert (
            InstancesConfig.model_validate_json(path.read_bytes())
            .instances["echo-instance"]
            .env
            == env
        )
        assert client.post("/api/instances/start", json=body).status_code == 200
        launch = processes.start_mock.await_args
        assert launch is not None
        child_env = launch.args[2]
        assert child_env["KIRI_SOURCE"] == "override"
        assert child_env["COPY"] == "manager"
        assert child_env["CASEKEY"] == "two"
        if os.name == "nt":
            assert "CaseKey" not in child_env
        else:
            assert child_env["CaseKey"] == "one"
        assert "KIRIBOT_ADMIN_TOKEN" not in child_env
        assert client.post("/api/instances/env/update", json=body).status_code == 422
        assert (
            client.post("/api/instances/env/update", json={**body, "env": {}}).status_code
            == 200
        )
        assert (
            InstancesConfig.model_validate_json(path.read_bytes())
            .instances["echo-instance"]
            .env
            == {}
        )


@pytest.mark.asyncio
async def test_start_preparation_and_process_share_environment(tmp_path: Path) -> None:
    service, processes = create_service(tmp_path)
    service.config.instances["echo-instance"].prepare.command = ["prepare-command"]
    preparation = AsyncMock()
    processes.run = preparation
    status = await service.start_instance("echo-instance")
    assert status.running and not status.preparing
    assert preparation.await_args is not None
    assert processes.start_mock.await_args is not None
    assert preparation.await_args.args[2] == processes.start_mock.await_args.args[2]
    environment = preparation.await_args.args[2]
    assert (
        service.authenticate_instance(environment["MANAGER_TOKEN"]) == "echo-instance"
    )
    assert not service._preparation_tokens
    await service.close()
