"""Satori 外部与内部 WebSocket 会话"""

from fastapi import WebSocket

from kiribot.models.internal_auth import InternalIdentity
from kiribot.services.gateway.transport import ForwardConnection, ReverseConnection
from kiribot.services.internal_auth import InternalAuthService


class SatoriExternalSession(ForwardConnection):
    def __init__(self, connection_name: str, url: str, token: str | None) -> None:
        super().__init__(connection_name, url)
        self.token = token
        self.sequence: int | None = None
        self.ready_payload: dict | None = None

    def headers(self) -> dict[str, str]:
        return {}

    async def handshake(self) -> None:
        body: dict[str, str | int] = {}
        if self.token is not None:
            body['token'] = self.token
        if self.sequence is not None:
            body['sn'] = self.sequence
        await self.send({'op': 3, 'body': body})
        payload = await self.receive()
        if payload.get('op') != 4 or not isinstance(payload.get('body'), dict):
            raise ValueError('Satori 服务未返回 READY')
        self.ready_payload = payload
        self.ready = True


class SatoriInternalSession(ReverseConnection):
    def __init__(
        self,
        connection_name: str,
        websocket: WebSocket,
        ready_payload: dict,
        internal_auth: InternalAuthService,
        client_id: str,
    ) -> None:
        super().__init__(connection_name, websocket)
        self.ready_payload = ready_payload
        self.internal_auth = internal_auth
        self.client_id = client_id
        self.identity: InternalIdentity | None = None

    async def handshake(self) -> None:
        payload = await self.receive()
        if payload.get('op') != 3 or not isinstance(payload.get('body'), dict):
            raise ValueError('内部 Satori 客户端必须先发送 IDENTIFY')
        token = payload['body'].get('token')
        self.identity = self.internal_auth.authenticate(token) if isinstance(token, str) else None
        if self.identity is None or self.identity.client_id != self.client_id:
            raise ValueError('内部 Satori 客户端令牌不匹配')
        await self.send(self.ready_payload)
        self.ready = True
