"""验证模板部署的独立性、失败恢复、配置持久化与管理入口"""

import asyncio
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from kiribot.clients.process import ProcessClient
from kiribot.controller.app import create_app
from kiribot.models.instances import InstancesConfig
from kiribot.models.templates import DeployRequest, TemplateOperation, TemplatesConfig
from kiribot.services.instances import InstanceService, InvalidInstanceConfigError
from kiribot.services.internal_auth import InternalAuthService
from kiribot.services.templates import get_template_service
from kiribot.services.templates.service import TemplateService

PROJECT = Path(__file__).resolve().parents[2]


def create_service(
    root: Path, monkeypatch: pytest.MonkeyPatch, source_type: str = "local"
) -> TemplateService:
    monkeypatch.chdir(root)
    source = root / "templates" / "demo"
    source.mkdir(parents=True)
    (source / "prepare.py").write_text(
        "from pathlib import Path\n"
        "import os\n"
        "assert 'KIRIBOT_ADMIN_TOKEN' not in os.environ\n"
        "assert os.environ['PORT']\n"
        "Path('prepared.txt').write_text(os.environ['CUSTOM'])\n"
        "print('preparation complete', flush=True)\n"
    )
    (source / ".gitignore").write_text("prepared.txt\n")
    (source / ".git").mkdir()
    (source / ".git" / "source-marker").write_text("do not copy")
    source_config = (
        {"type": "preset", "template_name": "demo"}
        if source_type == "preset"
        else {"type": "local", "path": "templates/demo"}
    )
    path = root / "template.json"
    path.write_text(
        json.dumps(
            {
                "templates": {
                    "demo": {
                        "name": "Demo",
                        "source": source_config,
                        "prepare": {
                            "command": [sys.executable, "prepare.py"],
                            "timeout_seconds": 2,
                        },
                        "run": {
                            "command": [
                                sys.executable,
                                "-c",
                                "import time; time.sleep(60)",
                            ]
                        },
                    }
                }
            }
        )
    )
    instances = InstanceService.from_config_file(
        root / "instances.json",
        InternalAuthService(),
        "127.0.0.1",
        8000,
        port_allocator=lambda: 18080,
    )
    return TemplateService(path, instances, root, root / "log")


def request(instance_id: str = "first") -> DeployRequest:
    return DeployRequest(
        template_id="demo",
        instance_id=instance_id,
        name="Demo",
        env={
            "CUSTOM": "original",
            "PORT": "{{{port}}}",
            "KIRIBOT_INSTANCE_TOKEN": "{{{instance_token}}}",
        },
    )


async def finished(
    service: TemplateService, operation: TemplateOperation
) -> TemplateOperation:
    async with asyncio.timeout(10):
        while operation.state in {"pending", "running"}:
            await asyncio.sleep(0.01)
    return operation


def test_default_config_does_not_validate_template_files(tmp_path: Path) -> None:
    path = tmp_path / "missing" / "template.json"
    result = TemplateService._load_config(path)
    example = TemplatesConfig.model_validate_json(
        (PROJECT / "config/template.example.json").read_text()
    )
    assert result == example
    path.write_text('{"templates": {}}')
    assert not TemplateService._load_config(path).templates
    path.write_text('{"templates": {"secret": {"name": "sensitive-value"}}}')
    with pytest.raises(ValueError, match="template.json") as error:
        TemplateService._load_config(path)
    assert "sensitive-value" not in str(error.value)


@pytest.mark.parametrize("source_type", ["preset", "local"])
@pytest.mark.asyncio
async def test_deploy_then_prepare_from_independent_instance(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source_type: str
) -> None:
    service = create_service(tmp_path, monkeypatch, source_type)
    operation = await finished(service, service.deploy(request()))
    assert operation.state == "succeeded", operation.error
    directory = tmp_path / "instances/first"
    assert (directory / "prepared.txt").read_text() == "original"
    assert not (directory / ".git/source-marker").exists()
    assert (directory / ".gitignore").exists()
    assert (
        await asyncio.to_thread(
            subprocess.check_output,
            ["git", "rev-parse", "--show-toplevel"],
            cwd=directory,
            text=True,
        )
    ).strip() == str(directory)
    config = InstancesConfig.model_validate_json(
        (tmp_path / "instances.json").read_text()
    )
    assert "prepared" not in config.instances["first"].model_dump()
    assert config.instances["first"].prepare.timeout_seconds == 2
    service.config.templates.clear()
    (tmp_path / "templates/demo/prepare.py").write_text(
        "raise RuntimeError('template changed')"
    )
    await service.instances.replace_environment(
        "first", {"CUSTOM": "instance", "PORT": "{{{port}}}"}
    )
    operation = await finished(service, service.prepare("first"))
    assert operation.state == "succeeded", operation.error
    assert (directory / "prepared.txt").read_text() == "instance"
    assert "preparation complete" in await service.log(operation.operation_id)
    assert not service.instances._preparation_tokens
    await service.close()


@pytest.mark.asyncio
async def test_failure_blocks_start_and_can_retry_after_restart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = create_service(tmp_path, monkeypatch)
    (tmp_path / "templates/demo/prepare.py").write_text(
        "print('broken'); raise SystemExit(9)"
    )
    deployment = request()
    deployment.auto_start = True
    operation = await finished(service, service.deploy(deployment))
    assert operation.state == "failed"
    assert "退出码 9" in (operation.error or "")
    assert "broken" in await service.log(operation.operation_id)
    assert not service.instances.get("first").running
    with pytest.raises(InvalidInstanceConfigError, match="准备失败"):
        await service.instances.start_instance("first")
    await service.instances.start()
    assert not service.instances.get("first").running
    restored = InstanceService.from_config_file(
        tmp_path / "instances.json",
        InternalAuthService(),
        "127.0.0.1",
        8000,
    )
    assert "prepared" not in restored.configuration("first").model_dump()
    (tmp_path / "instances/first/prepare.py").write_text("print('fixed')")
    replacement = TemplateService(
        tmp_path / "template.json", restored, tmp_path, tmp_path / "log"
    )
    assert (
        await finished(replacement, replacement.prepare("first"))
    ).state == "succeeded"
    await restored.start_instance("first")
    await restored.stop_instance("first")
    await replacement.close()
    await service.close()


@pytest.mark.asyncio
async def test_same_id_conflict_and_source_boundaries(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = create_service(tmp_path, monkeypatch)
    operation = service.deploy(request())
    with pytest.raises(InvalidInstanceConfigError):
        service.deploy(request())
    assert (await finished(service, operation)).state == "succeeded"
    with pytest.raises(InvalidInstanceConfigError):
        service.deploy(request())
    (tmp_path / "instances/occupied").mkdir()
    (tmp_path / "instances/occupied/keep").write_text("mine")
    operation = await finished(service, service.deploy(request("occupied")))
    assert operation.state == "failed"
    assert (tmp_path / "instances/occupied/keep").read_text() == "mine"
    source = service.config.templates["demo"].source
    assert source.type == "local"
    source.path = str(tmp_path / "templates/demo")
    assert (
        await finished(service, service.deploy(request("absolute")))
    ).state == "succeeded"
    (tmp_path / "templates/demo/escape").symlink_to(tmp_path)
    assert (
        await finished(service, service.deploy(request("symlink")))
    ).state == "failed"
    assert "symlink" not in service.instances.config.instances
    for value in ["../escape", "/absolute"]:
        with pytest.raises(ValidationError):
            request(value)
    await service.close()


@pytest.mark.asyncio
async def test_timeout_and_shutdown_leave_retryable_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = create_service(tmp_path, monkeypatch)
    (tmp_path / "templates/demo/prepare.py").write_text(
        "import time\nprint('waiting', flush=True)\ntime.sleep(60)"
    )
    deployment = request()
    deployment.prepare_timeout_seconds = 1
    operation = await finished(service, service.deploy(deployment))
    assert operation.state == "failed"
    assert "超时" in (operation.error or "")
    retry = service.prepare("first")
    async with asyncio.timeout(5):
        while retry.stage != "运行准备脚本":
            await asyncio.sleep(0.01)
    await service.close()
    assert retry.state == "cancelled"
    assert not service.instances.get("first").running
    assert not service.instances._preparation_tokens


@pytest.mark.asyncio
async def test_process_log_redacts_secrets_and_utf8(tmp_path: Path) -> None:
    environment = os.environ.copy()
    secret = "abc-SECRET-123"
    environment["TEST_TOKEN"] = secret
    path = tmp_path / "output.log"
    code = "import sys; sys.stdout.write('x' * 8188 + 'abc-SECRET-123' + '你好'); sys.stdout.flush()"
    await ProcessClient().run(
        [sys.executable, "-c", code], tmp_path, environment, path, 5
    )
    log = path.read_text()
    assert secret not in log
    assert "[REDACTED]你好" in log


def test_admin_api_deploy_and_poll(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = create_service(tmp_path, monkeypatch)
    app = create_app()
    app.dependency_overrides[get_template_service] = lambda: service
    with TestClient(app) as client:
        assert client.post("/api/templates/list").status_code == 401
        client.headers["Authorization"] = "Bearer test-admin-token"
        assert "demo" in client.post("/api/templates/list").json()
        response = client.post("/api/templates/deploy", json=request().model_dump())
        assert response.status_code == 202
        body = {"operation_id": response.json()["operation_id"]}
        status = response.json()
        for _ in range(200):
            status = client.post("/api/templates/operations/status", json=body).json()
            if status["state"] not in {"pending", "running"}:
                break
            time.sleep(0.01)
        assert status["state"] == "succeeded", status
        assert (
            "preparation complete"
            in client.post("/api/templates/operations/log", json=body).json()["text"]
        )
        assert (
            client.post(
                "/api/templates/operations/log", json={"operation_id": "../secret"}
            ).status_code
            == 404
        )


@pytest.mark.asyncio
async def test_preparation_credentials_and_start_exclusion(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = create_service(tmp_path, monkeypatch)
    script = tmp_path / "templates/demo/prepare.py"
    script.write_text("import time\ntime.sleep(.3)\n")
    operation = service.deploy(request())
    async with asyncio.timeout(5):
        while operation.stage != "运行准备脚本":
            await asyncio.sleep(0.01)
    token = service.instances._preparation_tokens["first"]
    identity = service.instances.internal_auth.authenticate(token)
    assert identity is not None and identity.subject_id == "first"
    with pytest.raises(InvalidInstanceConfigError, match="正在部署或准备"):
        await service.instances.start_instance("first")
    with pytest.raises(InvalidInstanceConfigError):
        await service.instances.replace_environment("first", {})
    assert (await finished(service, operation)).state == "succeeded"
    assert service.instances.internal_auth.authenticate(token) is None
    await service.close()


@pytest.mark.asyncio
async def test_git_source_rejected_and_git_worktree_metadata_excluded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = create_service(tmp_path, monkeypatch)
    service.config.templates["remote"] = TemplatesConfig.model_validate(
        {
            "templates": {
                "remote": {
                    "name": "Remote",
                    "source": {"type": "git", "url": "https://example.com/bot.git"},
                    "run": {"command": ["python"]},
                }
            }
        }
    ).templates["remote"]
    remote = request()
    remote.template_id = "remote"
    with pytest.raises(InvalidInstanceConfigError, match="Git 来源暂不支持"):
        service.deploy(remote)
    marker = tmp_path / "templates/demo/.git"
    (marker / "source-marker").unlink()
    marker.rmdir()
    marker.write_text("gitdir: /outside/metadata")
    assert (await finished(service, service.deploy(request()))).state == "succeeded"
    assert (tmp_path / "instances/first/.git").is_dir()
    await service.close()


@pytest.mark.asyncio
async def test_deploy_can_start_and_template_updates_do_not_change_command(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = create_service(tmp_path, monkeypatch)
    deployment = request()
    deployment.start = True
    operation = await finished(service, service.deploy(deployment))
    assert operation.state == "succeeded", operation.error
    assert service.instances.get("first").running
    with pytest.raises(InvalidInstanceConfigError, match="先停止"):
        service.prepare("first")
    service.config.templates["demo"].run.command = ["missing-program"]
    await service.instances.restart_instance("first")
    assert service.instances.get("first").running
    await service.instances.close()
    await service.close()


@pytest.mark.asyncio
@pytest.mark.skipif(os.name == "nt", reason="POSIX process groups")
async def test_timeout_cleans_child_after_parent_exits(tmp_path: Path) -> None:
    script = (
        "import subprocess, sys\n"
        'subprocess.Popen([sys.executable, "-c", '
        '"import time; from pathlib import Path; time.sleep(1); Path(\\"orphan\\").write_text(\\"bad\\")"])\n'
    )
    with pytest.raises(TimeoutError):
        await ProcessClient().run(
            [sys.executable, "-c", script], tmp_path, os.environ, tmp_path / "log", 0.2
        )
    await asyncio.sleep(1)
    assert not (tmp_path / "orphan").exists()


@pytest.mark.asyncio
async def test_every_start_restart_and_auto_start_runs_preparation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = create_service(tmp_path, monkeypatch)
    (tmp_path / "templates/demo/prepare.py").write_text(
        "from pathlib import Path\n"
        "path = Path('count')\n"
        "path.write_text(str(int(path.read_text()) + 1 if path.exists() else 1))\n"
    )
    deployment = request()
    deployment.start = True
    deployment.auto_start = True
    operation = await finished(service, service.deploy(deployment))
    assert operation.state == "succeeded", operation.error
    counter = tmp_path / "instances/first/count"
    assert counter.read_text() == "1"
    await service.instances.restart_instance("first")
    assert counter.read_text() == "2"
    await service.instances.stop_instance("first")
    operation = await finished(service, service.launch("first"))
    assert operation.state == "succeeded", operation.error
    assert counter.read_text() == "3"
    await service.instances.stop_instance("first")
    await service.instances.start()
    assert counter.read_text() == "4"
    await service.instances.stop_instance("first")
    (tmp_path / "instances/first/prepare.py").write_text("raise SystemExit(8)")
    with pytest.raises(InvalidInstanceConfigError, match="准备失败"):
        await service.instances.start_instance("first")
    assert not service.instances.get("first").running
    assert not service.instances._preparation_tokens
    await service.close()
    await service.instances.close()


@pytest.mark.asyncio
async def test_instance_shutdown_cancels_startup_preparation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = create_service(tmp_path, monkeypatch)
    assert (await finished(service, service.deploy(request()))).state == "succeeded"
    (tmp_path / "instances/first/prepare.py").write_text("import time; time.sleep(60)")
    task = asyncio.create_task(service.instances.start_instance("first"))
    async with asyncio.timeout(5):
        while "first" not in service.instances._preparation_tokens:
            await asyncio.sleep(0.01)
    await service.instances.close()
    assert task.cancelled()
    assert not service.instances.get("first").running
    assert not service.instances._maintenance
    assert not service.instances._preparation_tokens
    await service.close()


def test_creation_defaults_are_ordinary_environment_values(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = create_service(tmp_path, monkeypatch)
    assert DeployRequest(template_id="demo", instance_id="a", name="A").env is None
    assert service.list()["demo"].default_env == {
        "HOST": "127.0.0.1",
        "PORT": "{{{port}}}",
        "KIRIBOT_INSTANCE_TOKEN": "{{{instance_token}}}",
    }
    empty = DeployRequest(template_id="demo", instance_id="b", name="B", env={})
    assert empty.env == {}
    custom = DeployRequest(
        template_id="demo", instance_id="c", name="C", env={"SELF_PORT": "{{{port}}}"}
    )
    assert custom.env == {"SELF_PORT": "{{{port}}}"}


@pytest.mark.asyncio
async def test_default_environment_is_persisted_and_can_be_removed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = create_service(tmp_path, monkeypatch)
    for name in ("HOST", "PORT", "KIRIBOT_INSTANCE_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    (tmp_path / "templates/demo/prepare.py").write_text(
        "import os, json\n"
        "from pathlib import Path\n"
        "Path('keys.json').write_text(json.dumps([k for k in "
        "('HOST', 'PORT', 'KIRIBOT_INSTANCE_TOKEN') if k in os.environ]))\n"
    )
    deployment = DeployRequest(template_id="demo", instance_id="first", name="First")
    operation = await finished(service, service.deploy(deployment))
    assert operation.state == "succeeded"
    stored = InstancesConfig.model_validate_json(
        (tmp_path / "instances.json").read_text()
    )
    defaults = service.list()["demo"].default_env
    assert stored.instances["first"].env == defaults
    assert json.loads((tmp_path / "instances/first/keys.json").read_text()) == list(
        defaults
    )
    assert (
        service.instances.internal_auth.authenticate(defaults["KIRIBOT_INSTANCE_TOKEN"])
        is None
    )
    await service.instances.replace_environment("first", {})
    stored = InstancesConfig.model_validate_json(
        (tmp_path / "instances.json").read_text()
    )
    assert stored.instances["first"].env == {}
    await service.instances.start_instance("first")
    assert service.instances.configuration("first").env == {}
    assert json.loads((tmp_path / "instances/first/keys.json").read_text()) == []
    await service.instances.close()


@pytest.mark.parametrize("env", [None, {}, {"CUSTOM": "user"}])
@pytest.mark.asyncio
async def test_template_defaults_and_explicit_environment_are_persisted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, env: dict[str, str] | None
) -> None:
    service = create_service(tmp_path, monkeypatch)
    (tmp_path / "templates/demo/prepare.py").write_text("print('prepared')")
    template_defaults = {"CUSTOM": "template", "PORT": "19001"}
    service.config.templates["demo"].default_env = template_defaults.copy()
    defaults = service.list()["demo"].default_env
    assert defaults["PORT"] == "19001"
    assert defaults["HOST"] == "127.0.0.1"
    defaults["CUSTOM"] = "edited-copy"
    assert service.config.templates["demo"].default_env == template_defaults
    deployment = DeployRequest(
        template_id="demo", instance_id="first", name="First", env=env
    )
    operation = await finished(service, service.deploy(deployment))
    assert operation.state == "succeeded", operation.error
    stored = InstancesConfig.model_validate_json(
        (tmp_path / "instances.json").read_text()
    )
    assert stored.instances["first"].env == (
        service.list()["demo"].default_env if env is None else env
    )
    assert service.config.templates["demo"].default_env == template_defaults
    await service.close()
    await service.instances.close()


def test_list_api_returns_merged_defaults(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = create_service(tmp_path, monkeypatch)
    service.config.templates["demo"].default_env = {
        "SELF_PORT": "{{{port}}}",
        "PORT": "9000",
        "GATEWAY_URL": "{{{gateway_url:onebot_v11,}}}",
    }
    monkeypatch.setattr("kiribot.controller.lifespan.check_playwright", AsyncMock())
    app = create_app()
    app.dependency_overrides[get_template_service] = lambda: service
    with TestClient(
        app, headers={"Authorization": "Bearer test-admin-token"}
    ) as client:
        result = client.post("/api/templates/list", json={})
        assert result.status_code == 200
        assert result.json()["demo"]["default_env"] == service.list()["demo"].default_env
        assert client.post("/api/templates/environment/defaults", json={}).status_code == 404
