"""Instance 管理服务"""

from functools import lru_cache

from kiribot.infra.config import get_settings
from kiribot.services.gateway import get_gateway_service
from kiribot.services.gateway.parameters import connection_snapshot
from kiribot.services.instances.service import (
    InstanceAlreadyRunningError,
    InstanceNotFoundError,
    InstanceNotRunningError,
    InstanceService,
    InvalidInstanceConfigError,
)
from kiribot.services.internal_auth import get_internal_auth_service


@lru_cache
def get_instance_service() -> InstanceService:
    """按 Manager 与 Gateway 配置创建进程内共享的 Instance 服务"""
    settings = get_settings()
    gateway = get_gateway_service()
    return InstanceService.from_config_file(
        settings.instances_config_path,
        get_internal_auth_service(),
        settings.host,
        settings.port,
        log_directory=settings.log_directory,
        connection_provider=lambda: connection_snapshot(gateway.config),
    )


__all__ = [
    'InstanceAlreadyRunningError',
    'InstanceNotFoundError',
    'InstanceNotRunningError',
    'InstanceService',
    'InvalidInstanceConfigError',
    'get_instance_service',
]
