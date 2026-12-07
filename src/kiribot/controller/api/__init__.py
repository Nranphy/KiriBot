"""导出 Manager HTTP 与 WebSocket 路由，不初始化 Bot"""

from fastapi import APIRouter

from .admin import router as admin_router
from .gateway import router as gateway_router
from .health import router as health_router
from .internal import router as internal_router

router = APIRouter()
router.include_router(health_router)
router.include_router(admin_router)
router.include_router(internal_router)
router.include_router(gateway_router)
