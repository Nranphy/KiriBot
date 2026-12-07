"""Manager 应用创建、NoneBot 初始化与运行资源生命周期"""

from collections.abc import AsyncGenerator
from contextlib import AsyncExitStack, asynccontextmanager

import nonebot
from fastapi import APIRouter, FastAPI
from loguru import logger
from nonebot.adapters.onebot.v11 import Adapter as OneBotAdapter
from nonebot.adapters.satori import Adapter as SatoriAdapter

from kiribot.clients.database import get_database_client
from kiribot.infra.config import get_settings
from kiribot.infra.log import configure_logging
from kiribot.infra.network import local_url_host
from kiribot.infra.playwright import check_playwright
from kiribot.services.gateway import get_gateway_service
from kiribot.services.instances import get_instance_service
from kiribot.services.internal_auth import get_internal_auth_service
from kiribot.services.permissions import get_permission_service
from kiribot.services.templates import get_template_service
from kiribot.services.users import get_user_recorder, get_user_service


def initialize_nonebot() -> FastAPI:
    """服务启动后初始化 NoneBot 并注册 Matcher"""
    settings = get_settings()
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

    # 导入自动注册 Matcher
    from kiribot.controller import bot

    return nonebot.get_asgi()


@asynccontextmanager
async def manager_lifespan(app: FastAPI) -> AsyncGenerator[None]:
    """按依赖顺序启动共享资源，退出或启动失败时逆序清理"""
    # 浏览器检查
    logger.info('正在检查可选的 Chromium 浏览器文件')
    await check_playwright()
    # 启动服务单例和 NoneBot 单例，并注册退出时的清理回调
    services = (
        get_internal_auth_service(),
        get_database_client(),
        get_user_service(),
        get_permission_service(),
        get_user_recorder(),
        get_gateway_service(),
        get_instance_service(),
        get_template_service(),
    )
    async with AsyncExitStack() as stack:
        # 服务单例
        for service in services:
            stack.push_async_callback(service.close)
            await service.start()
        # NoneBot 单例
        bot_app: FastAPI = initialize_nonebot()
        await stack.enter_async_context(bot_app.router.lifespan_context(bot_app))
        logger.info('启动检查通过，Manager 已就绪')
        yield
    logger.info('Manager 已关闭')


def mount_controllers(app: FastAPI) -> None:
    """在应用初始化后挂载所有路由"""
    from kiribot.controller.api import router
    from kiribot.controller.webui import create_webui_router

    api_router = APIRouter(dependency_overrides_provider=app)
    api_router.include_router(router)
    app.mount('/api', api_router)

    # 前端路由
    app.include_router(create_webui_router())


def create_app() -> FastAPI:
    """创建主程序应用"""
    configure_logging()
    app = FastAPI(
        title='KiriBot Manager',
        lifespan=manager_lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    mount_controllers(app)
    return app
