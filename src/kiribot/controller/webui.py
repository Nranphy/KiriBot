"""前端构建文件的 HTTP 路由"""

from pathlib import Path

from fastapi import APIRouter, Request
from starlette.responses import Response
from starlette.staticfiles import StaticFiles


def create_webui_router() -> APIRouter:
    """根据当前工作目录创建前端路由，缺少构建产物时返回空路由组"""
    router = APIRouter()
    directory = Path.cwd() / 'webui' / 'dist'
    if not (directory / 'index.html').is_file():
        return router
    static_files = StaticFiles(directory=directory, html=True)

    @router.api_route('/{path:path}', methods=['GET', 'HEAD'], include_in_schema=False)
    async def serve_frontend(path: str, request: Request) -> Response:
        """返回构建目录中的文件，目录首页使用 index.html，未命中返回 404"""
        return await static_files.get_response(path or '.', request.scope)

    return router
