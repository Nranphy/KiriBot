"""验证环境插值的语法、函数契约、快照及资源幂等性"""

from unittest.mock import Mock

import pytest

from kiribot.services.gateway.parameters import ConnectionParameters
from kiribot.services.instances.environment import InstanceEnvironment
from kiribot.services.instances.placeholders import (
    FUNCTIONS,
    EnvironmentConfigError,
    PlaceholderFunction,
)


def environment() -> InstanceEnvironment:
    return InstanceEnvironment(
        "echo",
        "localhost",
        8000,
        {
            "one": ConnectionParameters("onebot_v11"),
            "two": ConnectionParameters("onebot_v11"),
            "satori": ConnectionParameters("satori"),
        },
    )


def test_interpolation_and_shared_resources() -> None:
    allocate = Mock(return_value=12345)
    values = environment().build(
        {
            "URLS": '["{{{gateway_url:onebot_v11,one}}}","{{{gateway_url:onebot_v11,two}}}"]',
            "PORT": "{{{port}}}",
            "SELF_PORT": "prefix:{{{ port }}}/{{{port}}}",
            "TOKEN": "{{{instance_token}}}",
            "COPY": "{{{instance_token}}}",
            "ID": "{{{instance_id}}}",
            "MANAGER": "{{{manager_url}}}",
        },
        "run-token",
        allocate,
    )
    allocate.assert_called_once_with()
    assert values["PORT"] == "12345"
    assert values["SELF_PORT"] == "prefix:12345/12345"
    assert values["TOKEN"] == values["COPY"] == "run-token"
    assert values["ID"] == "echo"
    assert values["MANAGER"] == "http://localhost:8000"
    assert values["URLS"] == (
        '["ws://localhost:8000/api/gateway/internal/instance%3Aecho/one/onebot/v11/ws",'
        '"ws://localhost:8000/api/gateway/internal/instance%3Aecho/two/onebot/v11/ws"]'
    )


@pytest.mark.parametrize(
    "value",
    [
        "{{{",
        "hello }}}",
        "{{{port}}",
        "{{{}}}",
        "{{{port:}}}",
        "{{{port:1}}}",
        "{{{missing}}}",
        "{{{env:{{{instance_id}}}}}}",
        "{{{gateway_url:onebot_v11,missing}}}",
        "{{{gateway_url:satori,one}}}",
        "{{{connection:onebot_v11,one,url}}}",
        "{{{gateway_url:onebot_v11,one,url}}}",
        "{{{gateway_url:onebot_v11}}}",
    ],
)
def test_invalid_templates_fail_before_resource_allocation(value: str) -> None:
    allocate = Mock()
    with pytest.raises(EnvironmentConfigError):
        environment().build({"FIRST": "{{{port}}}", "BAD": value}, "token", allocate)
    allocate.assert_not_called()


def test_preview_functions_do_not_allocate_resources() -> None:
    assert all(
        isinstance(function, PlaceholderFunction) for function in FUNCTIONS.values()
    )
    parts = environment().preview(
        "port={{{port}}};id={{{instance_id}}};token={{{instance_token}}}"
    )
    assert parts[0].value == "port="
    assert parts[1].status == "generated_at_start"
    assert parts[3].value == "echo"
    assert parts[5].sensitive and parts[5].value is None
    url = environment().preview("{{{gateway_url:satori,satori}}}")[0].value
    assert url is not None and url.endswith("/satori/v1/events")


@pytest.mark.parametrize('value', [
    '{{{gateway_url:onebot_v11,}}}',
    '{{{gateway_url:onebot_v11,   }}}',
    '{{{gateway_url:,one}}}',
    '{{{env:}}}',
])
def test_empty_arguments_fail_in_preview_and_resolution(value: str) -> None:
    env = environment()
    allocate = Mock()
    with pytest.raises(EnvironmentConfigError, match='参数为空，请补齐'):
        env.preview(value)
    with pytest.raises(EnvironmentConfigError, match='GATEWAY_URL:.*参数为空，请补齐'):
        env.build({'GATEWAY_URL': value}, 'token', allocate)
    allocate.assert_not_called()


def test_snapshot_and_non_recursive_substitution(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SOURCE", "{{{port}}}")
    monkeypatch.setenv("KIRIBOT_ADMIN_TOKEN", "secret")
    connections = {"one": ConnectionParameters("onebot_v11")}
    env = InstanceEnvironment("echo", "localhost", 80, connections)
    monkeypatch.setenv("SOURCE", "changed")
    connections.clear()
    allocate = Mock()
    values = env.build(
        {"COPY": "{{{env:SOURCE}}}", "URL": "{{{gateway_url:onebot_v11,one}}}"},
        "token",
        allocate,
    )
    assert values["COPY"] == "{{{port}}}"
    assert "KIRIBOT_ADMIN_TOKEN" not in values
    allocate.assert_not_called()
    assert env.preview("{{{env:SOURCE}}}")[0].sensitive


def test_plain_values_and_empty_configuration_do_not_inject_defaults() -> None:
    allocate = Mock()
    values = environment().build(
        {"PORT": "9000", "EMPTY": "", "KIRIBOT_INSTANCE_TOKEN": "custom"},
        "real-token",
        allocate,
    )
    assert values["PORT"] == "9000"
    assert values["EMPTY"] == ""
    assert values["KIRIBOT_INSTANCE_TOKEN"] == "custom"
    allocate.assert_not_called()
    env = environment()
    assert env.build({}, "token", allocate) == dict(env.context.inherited_env)


@pytest.mark.parametrize(
    ("host", "expected"),
    [
        ("0.0.0.0", "127.0.0.1"),
        ("::", "[::1]"),
        ("::1", "[::1]"),
        ("[::1]", "[::1]"),
        ("2001:db8::1", "[2001:db8::1]"),
        ("localhost", "localhost"),
    ],
)
def test_urls_derive_from_raw_host_and_port(host: str, expected: str) -> None:
    env = InstanceEnvironment(
        "echo", host, 8123, {"qq": ConnectionParameters("onebot_v11")}
    )
    assert env.context.manager_host == host
    assert env.context.manager_port == 8123
    config = {
        "MANAGER": "{{{manager_url}}}",
        "GATEWAY": "{{{gateway_url:onebot_v11,qq}}}",
    }
    values = env.build(config, "token", Mock())
    assert values["MANAGER"] == f"http://{expected}:8123"
    assert (
        values["GATEWAY"]
        == f"ws://{expected}:8123/api/gateway/internal/instance%3Aecho/qq/onebot/v11/ws"
    )
    assert env.preview(config["MANAGER"])[0].value == values["MANAGER"]
    assert env.preview(config["GATEWAY"])[0].value == values["GATEWAY"]
