"""Controller 与前端静态文件的统一挂载入口"""

from fastapi import APIRouter, FastAPI

from kiribot.controller.webui import create_webui_router


def mount_controllers(app: FastAPI) -> None:
    """在应用初始化后挂载所有路由"""
    # 导入 Controller 模块将自动注册 NoneBot 管理指令。
    from kiribot.controller.admin import router as admin_router
    from kiribot.controller.gateway import router as gateway_router
    from kiribot.controller.health import router as health_router
    from kiribot.controller.internal import router as internal_router

    # 后端路由
    api_router = APIRouter(dependency_overrides_provider=app)
    api_router.include_router(health_router)
    api_router.include_router(admin_router)
    api_router.include_router(internal_router)
    api_router.include_router(gateway_router)
    app.mount('/api', api_router)

    # 前端路由
    app.include_router(create_webui_router())
