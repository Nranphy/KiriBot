"""NoneBot 应用与 Gateway 适配器初始化"""

import nonebot
from fastapi import FastAPI
from nonebot.adapters.onebot.v11 import Adapter as OneBotAdapter
from nonebot.adapters.satori import Adapter as SatoriAdapter

from kiribot.infra.config import Settings
from kiribot.infra.network import local_url_host
from kiribot.services.gateway import get_gateway_service


def initialize_nonebot(settings: Settings) -> FastAPI:
    """初始化主动连接 Gateway 的 NoneBot 适配器，返回供生命周期管理的应用"""
    gateway = get_gateway_service()
    gateway_host = local_url_host(settings.host)
    onebot_clients = {
        f'ws://{gateway_host}:{settings.port}/api/gateway/internal/manager/{name}/onebot/v11/ws'
        for name, config in gateway.config.external.items()
        if config.protocol == 'onebot_v11'
    }
    satori_clients = [
        {
            'host': gateway_host,
            'port': settings.port,
            'path': f'api/gateway/internal/manager/{name}/satori',
            'token': gateway.internal_auth.manager_token,
        }
        for name, config in gateway.config.external.items()
        if config.protocol == 'satori' and config.mode == 'forward'
    ]
    nonebot.init(
        _env_file=(),
        driver='~fastapi+~httpx+~websockets',
        log_level=settings.log_level,
        command_start={'/'},
        onebot_v11_ws_urls=onebot_clients,
        onebot_v11_access_token=gateway.internal_auth.manager_token,
        satori_clients=satori_clients,
    )
    driver = nonebot.get_driver()
    for adapter in (OneBotAdapter, SatoriAdapter):
        driver.register_adapter(adapter)
    bot_app: FastAPI = nonebot.get_asgi()
    return bot_app
