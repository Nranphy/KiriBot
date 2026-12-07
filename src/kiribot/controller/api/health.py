"""公开的 HTTP 健康接口"""

from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel

router = APIRouter()


class HealthResponse(BaseModel):
    """Manager 健康状态"""

    status: Literal['ok'] = 'ok'


@router.get('/health', response_model=HealthResponse)
async def health() -> HealthResponse:
    """返回 HTTP 服务可响应状态，不检查外部连接和实例状态"""
    return HealthResponse()
