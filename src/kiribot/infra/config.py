"""加载 Manager 核心运行配置"""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """读取当前工作目录的 .env，环境变量优先；相对路径以工作目录为基准"""

    model_config = SettingsConfigDict(
        env_prefix='KIRIBOT_',
        env_file='.env',
        env_file_encoding='utf-8',
        extra='ignore',
    )

    host: str = Field(default='127.0.0.1', min_length=1)
    """HTTP 服务监听地址，默认仅允许本机访问"""

    port: int = Field(default=8000, ge=1, le=65535)
    """HTTP 服务监听端口，范围为 1 至 65535"""

    admin_token: str = Field(default='', repr=False)
    """管理接口 Bearer Token，留空时禁用管理 API，WebUI 无法登录"""

    gateway_config_path: Path = Path("config/gateway.json")
    """Gateway JSON 配置路径"""

    instances_config_path: Path = Path('config/instances.json')
    """Instance JSON 配置路径"""

    permissions_config_path: Path = Path('config/permissions.json')
    """权限 JSON 配置路径"""

    template_config_path: Path = Path('config/template.json')
    """模板列表 JSON 配置路径"""

    database_url: str = Field(
        default="sqlite+aiosqlite:///data/kiribot.db",
        min_length=1,
        repr=False,
    )
    """SQLAlchemy 异步数据库连接 URL，当前仅支持 SQLite"""

    log_level: Literal['DEBUG', 'INFO', 'WARNING', 'ERROR', 'CRITICAL'] = 'INFO'
    """控制台日志的最低输出级别，同时用于 Loguru 和 Uvicorn"""

    log_directory: Path = Path('log')
    """模板部署和 Instance 准备操作的日志目录"""

    playwright_timeout: float = Field(default=30, gt=0, le=300)
    """浏览器环境检查与 HTML 截图的超时秒数，必须大于零且不超过 300"""

    playwright_width: int = Field(default=720, gt=0)
    """HTML 截图默认视口宽度，单位为 CSS 像素，必须大于零"""

    playwright_resolution: int = Field(default=300, gt=0)
    """HTML 截图默认渲染分辨率，单位为 DPI，必须大于零"""


@lru_cache
def get_settings() -> Settings:
    """返回当前 Manager 进程共享的配置"""
    return Settings()
