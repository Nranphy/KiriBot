"""验证统一凭据、客户端身份绑定和撤销行为"""

from unittest.mock import AsyncMock

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from kiribot.controller.internal.dependencies import require_instance
from kiribot.services.gateway.models import GatewayProtocol, SubscriberKey
from kiribot.services.gateway.registry import ConnectionRegistry, Subscriber
from kiribot.services.internal_auth import (
    InternalAuthService,
    get_internal_auth_service,
)


def test_tokens_identify_runs_and_manager_is_separate() -> None:
    auth = InternalAuthService()
    first, second = auth.issue_instance("echo"), auth.issue_instance("echo")
    assert first != second != auth.manager_token
    one, two = auth.authenticate(first), auth.authenticate(second)
    assert one is not None and two is not None
    assert one.subject_id == two.subject_id == "echo"
    assert one.run_id != two.run_id
    assert one.client_id == "instance:echo"
    manager = auth.authenticate(auth.manager_token)
    assert manager is not None and manager.client_id == "manager"
    auth.revoke(first)
    assert auth.authenticate(first) is None
    assert auth.authenticate(second) == two


@pytest.mark.asyncio
async def test_revoke_closes_only_matching_run() -> None:
    auth = InternalAuthService()
    registry = ConnectionRegistry(auth)
    auth.subscribe(registry.disconnect_run)
    first, second = auth.issue_instance("a"), auth.issue_instance("b")
    connection, other = AsyncMock(), AsyncMock()
    key = SubscriberKey("qq", "instance:a")
    other_key = SubscriberKey("qq", "instance:b")
    registry.subscribers[key] = Subscriber(
        "qq",
        "instance:a",
        GatewayProtocol.ONEBOT_V11,
        connection,
        identity=auth.authenticate(first),
    )
    registry.subscribers[other_key] = Subscriber(
        "qq",
        "instance:b",
        GatewayProtocol.ONEBOT_V11,
        other,
        identity=auth.authenticate(second),
    )
    auth.revoke(first)
    assert auth.authenticate(first) is None
    await auth.drain()
    assert key not in registry.subscribers
    assert other_key in registry.subscribers
    connection.close.assert_awaited_once_with(1008)
    other.close.assert_not_awaited()
    await auth.close()


def test_internal_http_accepts_instance_but_not_manager() -> None:
    auth = InternalAuthService()
    app = FastAPI()
    app.dependency_overrides[get_internal_auth_service] = lambda: auth

    @app.post("/internal")
    async def endpoint(identity: str = Depends(require_instance)):
        return {"instance_id": identity}

    token = auth.issue_instance("echo")
    with TestClient(app) as client:
        assert client.post(
            "/internal", headers={"Authorization": f"Bearer {token}"}
        ).json() == {"instance_id": "echo"}
        assert (
            client.post(
                "/internal", headers={"Authorization": f"Bearer {auth.manager_token}"}
            ).status_code
            == 401
        )
        auth.revoke(token)
        assert (
            client.post(
                "/internal", headers={"Authorization": f"Bearer {token}"}
            ).status_code
            == 401
        )
