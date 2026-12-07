"""为占位符提供独立、只读的连接参数快照"""

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from urllib.parse import quote

from kiribot.infra.network import local_url_host
from kiribot.models.gateway import GatewayConfig


@dataclass(frozen=True)
class ConnectionParameters:
    """只包含生成内部连接参数所需的信息，不携带外部凭据"""

    protocol: str

    def url(
        self,
        manager_host: str,
        manager_port: int,
        instance_id: str,
        connection_name: str,
    ) -> str:
        """生成实例专属的内部地址"""
        base = f'ws://{local_url_host(manager_host)}:{manager_port}'
        client = quote(f'instance:{instance_id}', safe='')
        name = quote(connection_name, safe='')
        suffix = 'onebot/v11/ws' if self.protocol == 'onebot_v11' else 'satori/v1/events'
        return f'{base}/api/gateway/internal/{client}/{name}/{suffix}'


def connection_snapshot(config: GatewayConfig) -> Mapping[str, ConnectionParameters]:
    """复制协议信息，当前运行不再受后续配置变更影响"""
    return MappingProxyType({name: ConnectionParameters(item.protocol) for name, item in config.external.items()})
