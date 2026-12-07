"""Manager 运行资源的启动顺序与清理"""

from collections.abc import AsyncGenerator
from contextlib import AsyncExitStack, asynccontextmanager

from fastapi import FastAPI
from loguru import logger

from kiribot.clients.database import get_database_client
from kiribot.infra.config import Settings
from kiribot.infra.log import configure_logging
from kiribot.infra.playwright import check_playwright
from kiribot.services.gateway import get_gateway_service
from kiribot.services.instances import get_instance_service
from kiribot.services.internal_auth import get_internal_auth_service
from kiribot.services.permissions import get_permission_service
from kiribot.services.templates import get_template_service
from kiribot.services.users import get_user_recorder, get_user_service


@asynccontextmanager
async def manager_lifespan(app: FastAPI, *, bot_app: FastAPI, settings: Settings) -> AsyncGenerator[None]:
    """按依赖顺序启动共享资源，退出或启动失败时逆序清理"""
    configure_logging(settings.log_level)
    logger.info('正在检查可选的 Chromium 浏览器文件')
    await check_playwright(settings.playwright_timeout)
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
        for service in services:
            # 先登记清理，以便启动中途失败时释放已取得的资源。
            stack.push_async_callback(service.close)
            await service.start()
        await stack.enter_async_context(bot_app.router.lifespan_context(bot_app))
        logger.info('启动检查通过，Manager 已就绪')
        yield
    logger.info('Manager 已关闭')
