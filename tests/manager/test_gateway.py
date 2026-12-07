"""验证 OneBot Gateway 的登记、广播与 Action 关联"""

import asyncio
import json
from pathlib import Path
from typing import cast

import pytest
from fastapi import FastAPI, WebSocketDisconnect
from fastapi.testclient import TestClient
from pydantic import ValidationError
from websockets.asyncio.server import ServerConnection, serve

from kiribot.controller.routes.gateway import router
from kiribot.models.gateway import GatewayConfig
from kiribot.services.gateway import GatewayService, get_gateway_service
from kiribot.services.gateway.models import ConnectionState, GatewayProtocol
from kiribot.services.gateway.onebot11.session import OneBot11ForwardSession
from kiribot.services.internal_auth import InternalAuthService

HEADERS = {"X-Self-ID": "10001", "X-Client-Role": "Universal"}


def create_client(token: str | None = None) -> TestClient:
    config = GatewayConfig.model_validate(
        {
            "external": {
                "napcat-1": {
                    "protocol": "onebot_v11",
                    "mode": "reverse",
                    "platform": "qq",
                    "token": token,
                },
                "napcat-2": {
                    "protocol": "onebot_v11",
                    "mode": "reverse",
                    "platform": "qq",
                    "token": token,
                },
            }
        }
    )
    app = FastAPI()
    gateway = GatewayService(
        config, internal_auth=InternalAuthService(), request_timeout=0.1
    )
    app.state.gateway = gateway
    app.dependency_overrides[get_gateway_service] = lambda: gateway
    app.include_router(router, prefix="/api")
    return TestClient(app)


def external(name: str) -> str:
    return f"/api/gateway/external/{name}/onebot/v11/ws"


def internal(client_id: str, name: str = "napcat-1") -> str:
    client_id = "manager" if client_id == "manager" else f"instance:{client_id}"
    return f"/api/gateway/internal/{client_id}/{name}/onebot/v11/ws"


def internal_headers(client: TestClient, subject: str = "instance") -> dict[str, str]:
    app = cast(FastAPI, client.app)
    gateway: GatewayService = app.state.gateway
    token = (
        gateway.internal_auth.manager_token
        if subject == "manager"
        else gateway.internal_auth.issue_instance(subject)
    )
    return {"Authorization": f"Bearer {token}"}


def test_missing_config_and_validation(tmp_path: Path) -> None:
    path = tmp_path / "nested/gateway.json"
    assert (
        GatewayService.from_config_file(
            path, internal_auth=InternalAuthService()
        ).config.external
        == {}
    )
    assert path.read_text() == "{}"
    entry = {"protocol": "onebot_v11", "mode": "reverse", "platform": "qq"}
    path.write_text(json.dumps({"external": {"manager": entry, "internal": entry}}))
    assert set(
        GatewayService.from_config_file(
            path, internal_auth=InternalAuthService()
        ).config.external
    ) == {
        "manager",
        "internal",
    }
    path.write_text(json.dumps({"external": {"bad/name": entry}}))
    with pytest.raises(ValueError, match="gateway.json"):
        GatewayService.from_config_file(path, internal_auth=InternalAuthService())


def test_ready_event_and_echo_routing() -> None:
    with create_client() as client:
        headers = internal_headers(client)
        with (
            client.websocket_connect(external("napcat-1"), headers=HEADERS) as upstream,
            client.websocket_connect(
                internal("manager"), headers=internal_headers(client, "manager")
            ) as manager,
            client.websocket_connect(internal("instance"), headers=headers) as instance,
        ):
            assert manager.receive_json()["sub_type"] == "connect"
            assert instance.receive_json()["sub_type"] == "connect"
            event = {
                "post_type": "message",
                "self_id": 10001,
                "message": "hello",
            }
            upstream.send_json(event)
            assert manager.receive_json() == event
            assert instance.receive_json() == event
            manager.send_json({"action": "get_status", "echo": "same"})
            first = upstream.receive_json()
            instance.send_json({"action": "get_status", "echo": "same"})
            second = upstream.receive_json()
            assert first["echo"] != second["echo"]
            upstream.send_json(
                {"status": "ok", "data": "instance", "echo": second["echo"]}
            )
            upstream.send_json(
                {"status": "ok", "data": "manager", "echo": first["echo"]}
            )
            assert instance.receive_json()["data"] == "instance"
            assert manager.receive_json()["data"] == "manager"


def test_internal_requires_external_and_duplicate_external_is_rejected() -> None:
    with create_client() as client:
        headers = internal_headers(client)
        with (
            pytest.raises(WebSocketDisconnect),
            client.websocket_connect(internal("instance"), headers=headers),
        ):
            pass
        with client.websocket_connect(external("napcat-1"), headers=HEADERS):
            with (
                pytest.raises(WebSocketDisconnect),
                client.websocket_connect(external("napcat-1"), headers=HEADERS),
            ):
                pass
            with client.websocket_connect(external("napcat-2"), headers=HEADERS):
                pass


def test_forward_config_rejects_reverse_external_endpoint() -> None:
    config = GatewayConfig.model_validate(
        {
            "external": {
                "napcat": {
                    "protocol": "onebot_v11",
                    "mode": "forward",
                    "platform": "qq",
                    "url": "ws://127.0.0.1:3001/",
                }
            }
        }
    )
    app = FastAPI()
    gateway = GatewayService(config, internal_auth=InternalAuthService())
    app.state.gateway = gateway
    app.dependency_overrides[get_gateway_service] = lambda: gateway
    app.include_router(router, prefix="/api")
    with (
        TestClient(app) as client,
        pytest.raises(WebSocketDisconnect),
        client.websocket_connect(external("napcat"), headers=HEADERS),
    ):
        pass


def test_config_discriminates_protocol_fields() -> None:
    with pytest.raises(ValidationError):
        GatewayConfig.model_validate({"internal_token": "must-not-be-configured"})
    with pytest.raises(ValidationError):
        GatewayConfig.model_validate({"external": {"bad": {"protocol": "onebot_v11"}}})
    with pytest.raises(ValidationError):
        GatewayConfig.model_validate(
            {
                "external": {
                    "bad": {"protocol": "satori", "mode": "reverse", "self_id": "1"}
                }
            }
        )

    for connection in (
        {"protocol": "onebot_v11", "mode": "reverse"},
        {"protocol": "satori", "url": "http://127.0.0.1:5500"},
        {
            "protocol": "onebot_v11",
            "mode": "reverse",
            "platform": "discord",
        },
        {
            "protocol": "satori",
            "platform": "discord",
            "url": "http://127.0.0.1:5500",
        },
    ):
        with pytest.raises(ValidationError):
            GatewayConfig.model_validate({"external": {"bad": connection}})

    forward = GatewayConfig.model_validate(
        {
            "external": {
                "napcat": {
                    "protocol": "onebot_v11",
                    "mode": "forward",
                    "platform": "qq",
                    "url": "ws://127.0.0.1:3001/",
                }
            }
        }
    )
    assert forward.external["napcat"].mode == "forward"
    for invalid_url in ("http://127.0.0.1:3001/", "ws:///missing-host"):
        with pytest.raises(ValidationError):
            GatewayConfig.model_validate(
                {
                    "external": {
                        "napcat": {
                            "protocol": "onebot_v11",
                            "mode": "forward",
                            "platform": "qq",
                            "url": invalid_url,
                        }
                    }
                }
            )


def test_internal_token_is_generated_per_gateway() -> None:
    first = GatewayService(
        internal_auth=InternalAuthService()
    ).internal_auth.manager_token
    second = GatewayService(
        internal_auth=InternalAuthService()
    ).internal_auth.manager_token
    assert first != second
    assert len(first) >= 32


@pytest.mark.asyncio
async def test_forward_connection_reconnects_and_uses_bearer_token() -> None:
    attempts = 0
    second_connection = asyncio.Event()
    authorization: list[str | None] = []

    async def handler(websocket: ServerConnection) -> None:
        nonlocal attempts
        attempts += 1
        assert websocket.request is not None
        authorization.append(websocket.request.headers.get("authorization"))
        await websocket.send(
            json.dumps(
                {
                    "time": 0,
                    "self_id": 10001,
                    "post_type": "meta_event",
                    "meta_event_type": "lifecycle",
                    "sub_type": "connect",
                }
            )
        )
        if attempts == 1:
            await websocket.close()
            return
        second_connection.set()
        await websocket.wait_closed()

    async with serve(handler, "127.0.0.1", 0) as server:
        port = server.sockets[0].getsockname()[1]
        config = GatewayConfig.model_validate(
            {
                "external": {
                    "napcat": {
                        "protocol": "onebot_v11",
                        "mode": "forward",
                        "platform": "qq",
                        "url": f"ws://127.0.0.1:{port}/",
                        "token": "secret",
                    }
                }
            }
        )
        gateway = GatewayService(config, internal_auth=InternalAuthService())
        await gateway.start()
        try:
            async with asyncio.timeout(5):
                await second_connection.wait()
                while gateway.connection_states.get("napcat") != ConnectionState.READY:
                    await asyncio.sleep(0.01)
            external_session = gateway.registry.get_external(
                "napcat", GatewayProtocol.ONEBOT_V11
            )
            assert external_session is not None
            assert isinstance(external_session.connection, OneBot11ForwardSession)
            assert external_session.connection.self_id == "10001"
            assert attempts >= 2
            assert authorization == ["Bearer secret", "Bearer secret"]
        finally:
            await gateway.close()


def test_internal_identity_cannot_impersonate_another_client() -> None:
    with (
        create_client() as client,
        client.websocket_connect(external("napcat-1"), headers=HEADERS),
    ):
        headers = internal_headers(client, "alice")
        for target in ("bob", "manager"):
            with (
                pytest.raises(WebSocketDisconnect),
                client.websocket_connect(internal(target), headers=headers),
            ):
                pass
        with client.websocket_connect(internal("alice"), headers=headers) as websocket:
            assert websocket.receive_json()["sub_type"] == "connect"


def test_revoked_token_closes_existing_gateway_session() -> None:
    with create_client() as client:
        gateway = cast(FastAPI, client.app).state.gateway
        token = gateway.internal_auth.issue_instance("alice")
        with (
            client.websocket_connect(external("napcat-1"), headers=HEADERS),
            client.websocket_connect(
                internal("alice"), headers={"Authorization": f"Bearer {token}"}
            ) as websocket,
        ):
            websocket.receive_json()
            assert client.portal is not None
            client.portal.call(gateway.internal_auth.revoke, token)
            client.portal.call(gateway.internal_auth.drain)
            with pytest.raises(WebSocketDisconnect):
                websocket.receive_json()
