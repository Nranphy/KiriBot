import asyncio
import os
import sys
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import cast
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from kiribot.clients.process import ProcessClient
from kiribot.controller.app import create_app
from kiribot.models.instances import InstancesConfig
from kiribot.services.gateway.parameters import ConnectionParameters
from kiribot.services.instances import (
    InstanceAlreadyRunningError,
    InstanceNotRunningError,
    InstanceService,
    get_instance_service,
)
from kiribot.services.internal_auth import InternalAuthService
from kiribot.services.templates import get_template_service
from kiribot.services.templates.service import TemplateService


class FakeProcess:
    pid = 31415
    returncode: int | None = None

    async def wait(self) -> int:
        await asyncio.Event().wait()
        return 0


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
                    "auto_start": False,
                    "env": {
                        "GATEWAY_URL": "{{{gateway_url:onebot_v11,napcat-1}}}",
                        "PORT": "{{{port}}}",
                        "MANAGER_URL": "{{{manager_url}}}",
                        "KIRIBOT_INSTANCE_TOKEN": "{{{instance_token}}}",
                    },
                }
            }
        }
    )
    process_client = FakeProcessClient()
    service = InstanceService(
        config,
        InternalAuthService(),
        "0.0.0.0",
        8000,
        process_client,
        lambda: 18080,
        connection_provider=lambda: {
            "napcat-1": ConnectionParameters("onebot_v11"),
            "another": ConnectionParameters("onebot_v11"),
        },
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
                "instance%3Aecho-instance/napcat-1/onebot/v11/ws"
            ),
            "PORT": "18080",
            "MANAGER_URL": "http://127.0.0.1:8000",
            "KIRIBOT_INSTANCE_TOKEN": service._tokens["echo-instance"],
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


def configure_operation_routes(app, instances: InstanceService, tmp_path: Path) -> None:
    """为路由测试装配真实后台操作服务"""
    templates = TemplateService(
        tmp_path / "template.json", instances, tmp_path, tmp_path / "log"
    )
    app.dependency_overrides[get_template_service] = lambda: templates


def completed_operation(client: TestClient, response) -> dict:
    """等待已受理的后台操作，失败也返回终态供测试断言"""
    assert response.status_code == 202
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        result = client.post(
            "/api/templates/operations/status",
            json={"operation_id": response.json()["operation_id"]},
        ).json()
        if result["state"] not in ("pending", "running"):
            return result
        time.sleep(0.01)
    raise AssertionError("后台操作未完成")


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
        response = client.post(
            "/api/instances/start/submit", json={"instance_id": "missing"}
        )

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
    configure_operation_routes(app, service, tmp_path)

    with TestClient(
        app, headers={"Authorization": "Bearer test-admin-token"}
    ) as client:
        body = {"instance_id": "echo-instance"}
        assert client.post("/api/instances/status", params=body).status_code == 422
        stopped = client.post("/api/instances/status", json=body)
        assert client.post("/api/instances/start", json=body).status_code == 404
        assert client.post("/api/instances/restart", json=body).status_code == 404
        started = completed_operation(
            client, client.post("/api/instances/start/submit", json=body)
        )
        restarted = completed_operation(
            client, client.post("/api/instances/restart/submit", json=body)
        )
        stopped_again = client.post("/api/instances/stop", json=body)
        restart_stopped = completed_operation(
            client, client.post("/api/instances/restart/submit", json=body)
        )

    assert stopped.status_code == 200
    assert not stopped.json()["running"]
    assert started["state"] == "succeeded"
    assert restarted["state"] == "succeeded"
    assert not stopped_again.json()["running"]
    assert restart_stopped["state"] == "failed"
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
    configure_operation_routes(app, service, tmp_path)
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

        def preview(value: str):
            return client.post(
                "/api/instances/env/preview", json={**body, "value": value}
            )

        assert preview("{{{env:KIRI_SOURCE}}}").json() == {
            "parts": [{"value": None, "status": "resolved", "sensitive": True}]
        }
        assert preview("{{{env:KIRIBOT_ADMIN_TOKEN}}}").status_code == 422
        assert preview("{{{port}}}").json() == {
            "parts": [
                {"status": "generated_at_start", "value": None, "sensitive": False}
            ]
        }
        assert (
            client.post(
                "/api/instances/env/update", json={**body, "env": env}
            ).status_code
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
        assert (
            completed_operation(
                client, client.post("/api/instances/start/submit", json=body)
            )["state"]
            == "succeeded"
        )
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
            client.post(
                "/api/instances/env/update", json={**body, "env": {}}
            ).status_code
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
    identity = service.internal_auth.authenticate(environment["KIRIBOT_INSTANCE_TOKEN"])
    assert identity is not None and identity.subject_id == "echo-instance"
    assert not service._preparation_tokens
    await service.close()


@pytest.mark.asyncio
async def test_instance_can_reference_multiple_connections(
    tmp_path: Path,
) -> None:
    """通过环境引用多条连接，实例无顶层关联字段"""
    service, processes = create_service(tmp_path)
    service.config.instances["echo-instance"].env.update(
        {
            "SECOND_URL": "{{{gateway_url:onebot_v11,another}}}",
            "SECOND_TOKEN": "{{{instance_token}}}",
        }
    )
    try:
        status = await service.start_instance("echo-instance")
        assert "connection" not in status.model_dump()
        assert processes.start_mock.await_args is not None
        env = processes.start_mock.await_args.args[2]
        assert env["GATEWAY_URL"].endswith(
            "/instance%3Aecho-instance/napcat-1/onebot/v11/ws"
        )
        assert env["SECOND_URL"].endswith(
            "/instance%3Aecho-instance/another/onebot/v11/ws"
        )
        assert (
            env["SECOND_TOKEN"]
            == env["KIRIBOT_INSTANCE_TOKEN"]
            == service._tokens["echo-instance"]
        )
    finally:
        await service.close()


@pytest.mark.asyncio
async def test_run_tokens_rotate_and_failure_revokes(tmp_path: Path) -> None:
    service, processes = create_service(tmp_path)
    await service.start_instance("echo-instance")
    first = service._tokens["echo-instance"]
    await service.restart_instance("echo-instance")
    second = service._tokens["echo-instance"]
    assert first != second
    assert service.internal_auth.authenticate(first) is None
    await service.stop_instance("echo-instance")
    assert service.internal_auth.authenticate(second) is None
    processes.start_mock.side_effect = OSError("failed")
    with pytest.raises(ValueError):
        await service.start_instance("echo-instance")
    assert not service._preparation_tokens
    assert not service._tokens
    assert all(
        item.kind == "manager" for item in service.internal_auth._identities.values()
    )
    await service.close()


@pytest.mark.asyncio
async def test_natural_exit_revokes_without_status_query(tmp_path: Path) -> None:
    service, processes = create_service(tmp_path)
    exited = asyncio.Event()

    class ExitingProcess(FakeProcess):
        async def wait(self) -> int:
            await exited.wait()
            self.returncode = 0
            return 0

    processes.start_mock.return_value = ExitingProcess()
    await service.start_instance("echo-instance")
    token = service._tokens["echo-instance"]
    exited.set()
    await asyncio.gather(*service._watchers)
    assert service.internal_auth.authenticate(token) is None
    await service.close()


@pytest.mark.asyncio
async def test_instance_without_gateway_placeholders_needs_no_connections(
    tmp_path: Path,
) -> None:
    service, processes = create_service(tmp_path)
    service.connection_provider = dict
    service.config.instances["echo-instance"].env = {
        "SELF_PORT": "{{{port}}}",
        "ID": "{{{instance_id}}}",
    }
    await service.start_instance("echo-instance")
    assert processes.start_mock.await_args is not None
    assert processes.start_mock.await_args.args[2]["SELF_PORT"] == "18080"
    await service.close()


@pytest.mark.asyncio
async def test_cancelled_preparation_revokes_token(tmp_path: Path) -> None:
    service, processes = create_service(tmp_path)
    entered = asyncio.Event()
    service.config.instances["echo-instance"].prepare.command = ["prepare"]

    async def prepare(*args, **kwargs):
        entered.set()
        await asyncio.Event().wait()

    processes.run = AsyncMock(side_effect=prepare)
    task = asyncio.create_task(service.start_instance("echo-instance"))
    await entered.wait()
    token = service._preparation_tokens["echo-instance"]
    identity = service.internal_auth.authenticate(token)
    assert identity is not None and identity.subject_id == "echo-instance"
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert service.internal_auth.authenticate(token) is None
    processes.start_mock.assert_not_awaited()
    await service.close()


@pytest.mark.asyncio
async def test_preparation_redacts_actual_token_under_custom_name(
    tmp_path: Path,
) -> None:
    service, _ = create_service(tmp_path)
    instance = service.config.instances["echo-instance"]
    instance.env = {"AUTH": "Bearer {{{instance_token}}}"}
    instance.prepare.command = [
        sys.executable,
        "-c",
        "import os; print(os.environ['AUTH'])",
    ]
    log = tmp_path / "custom-auth.log"
    async with service.maintenance("echo-instance"):
        environment = service.preparation_environment("echo-instance")
        token = service._preparation_tokens["echo-instance"]
        await service.run_preparation("echo-instance", environment, log)
        assert token not in log.read_text()
        assert log.read_text().strip() == "Bearer [REDACTED]"
    await service.close()


@pytest.mark.parametrize("instance_id", ["manager", "internal"])
@pytest.mark.asyncio
async def test_instance_names_are_independent_of_internal_routes(
    tmp_path: Path, instance_id: str
) -> None:
    service, _ = create_service(tmp_path)
    config = service.config.instances.pop("echo-instance")
    (tmp_path / "instances/echo-instance").rename(tmp_path / "instances" / instance_id)
    service.config = InstancesConfig(instances={instance_id: config})
    await service.start_instance(instance_id)
    identity = service.internal_auth.authenticate(service._tokens[instance_id])
    assert identity is not None
    assert identity.kind == "instance"
    assert identity.client_id == f"instance:{instance_id}"
    await service.close()
