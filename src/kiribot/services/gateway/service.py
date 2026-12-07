"""Gateway 总生命周期与协议服务协调器"""

import json
from pathlib import Path

from fastapi import WebSocket
from pydantic import ValidationError

from kiribot.models.gateway import GatewayConfig
from kiribot.services.gateway.models import ConnectionState, ProxyResponse
from kiribot.services.gateway.observation import UserObservationSink
from kiribot.services.gateway.onebot11 import OneBot11Gateway
from kiribot.services.gateway.registry import ConnectionRegistry
from kiribot.services.gateway.satori import SatoriGateway
from kiribot.services.internal_auth import InternalAuthService


class GatewayService:
    """装配共享注册表并协调 OneBot、Satori 协议服务"""

    def __init__(
        self,
        config: GatewayConfig | None = None,
        request_timeout: float = 30,
        observation_sink: UserObservationSink | None = None,
        config_path: Path | None = None,
        *,
        internal_auth: InternalAuthService,
    ) -> None:
        self.config = self._load_config(config_path) if config_path is not None else (config or GatewayConfig())
        self.internal_auth = internal_auth
        self.registry = ConnectionRegistry(self.internal_auth)
        self.internal_auth.subscribe(self.registry.disconnect_run)
        self.onebot11 = OneBot11Gateway(
            self.registry,
            self.config,
            self.internal_auth,
            request_timeout,
            observation_sink,
        )
        self.satori = SatoriGateway(
            self.registry,
            self.config,
            self.internal_auth,
            request_timeout,
            observation_sink,
        )

    @staticmethod
    def _load_config(path: Path) -> GatewayConfig:
        """创建缺失的默认文件并解析配置，错误包含路径及字段位置"""
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            try:
                with path.open('x', encoding='utf-8') as stream:
                    json.dump({}, stream)
            except FileExistsError:
                pass
            content = path.read_text(encoding='utf-8')
        except (OSError, UnicodeError) as error:
            raise ValueError(f'无法读取或创建配置 {path}：{error}') from error
        try:
            return GatewayConfig.model_validate_json(content)
        except ValidationError as error:
            details = '; '.join(
                f'{".".join(map(str, item["loc"])) or "$"}: {item["type"]}'
                for item in error.errors(include_input=False, include_context=False)
            )
            raise ValueError(f'配置 {path} 格式错误：{details}') from None

    @classmethod
    def from_config_file(
        cls,
        path: Path,
        observation_sink: UserObservationSink | None = None,
        *,
        internal_auth: InternalAuthService,
    ) -> GatewayService:
        return cls(observation_sink=observation_sink, config_path=path, internal_auth=internal_auth)

    @property
    def connection_states(self) -> dict[str, ConnectionState]:
        """返回适合管理面读取的连接状态快照"""
        return {key.name: state for key, state in self.registry.states.items()}

    async def start(self) -> None:
        await self.onebot11.start()
        await self.satori.start()

    async def serve_onebot_external(self, websocket: WebSocket, connection_name: str) -> None:
        await self.onebot11.serve_external(websocket, connection_name)

    async def serve_onebot_internal(self, websocket: WebSocket, client_id: str, connection_name: str) -> None:
        await self.onebot11.serve_internal(websocket, client_id, connection_name)

    async def serve_satori_internal(self, websocket: WebSocket, client_id: str, connection_name: str) -> None:
        await self.satori.serve_internal(websocket, client_id, connection_name)

    async def proxy_satori_api(
        self,
        client_id: str,
        connection_name: str,
        api_path: str,
        method: str,
        headers: dict[str, str],
        content: bytes,
        query: str = '',
    ) -> ProxyResponse:
        return await self.satori.proxy_api(client_id, connection_name, api_path, method, headers, content, query)

    async def close(self) -> None:
        await self.onebot11.close()
        await self.satori.close()
        await self.registry.close()
