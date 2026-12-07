"""Instance 运行配置与共享模型服务配置"""

from functools import cache
from pathlib import Path
from typing import Literal, Self

from pydantic import (
    AnyHttpUrl,
    Field,
    SecretStr,
    field_validator,
    model_validator,
)
from pydantic_settings import BaseSettings, SettingsConfigDict


class InstanceSettings(BaseSettings):
    """集中管理实例连接、运行目录和可选的模型服务"""

    model_config = SettingsConfigDict(
        extra="ignore",
        hide_input_in_errors=True,
    )

    openai_base_url: AnyHttpUrl = AnyHttpUrl("https://api.openai.com/v1")
    """OpenAI 兼容服务的 API 基础地址"""

    openai_api_key: SecretStr | None = Field(default=None, min_length=1)
    """访问模型服务的 API 密钥，启用模型服务时必填"""

    openai_model: str | None = Field(default=None, min_length=1)
    """请求模型服务时使用的模型标识，启用模型服务时必填"""

    gateway_url: str = Field(min_length=1)
    """Gateway 提供的 OneBot v11 内部 WebSocket 地址"""

    kiribot_instance_token: str = Field(min_length=1)
    """Manager 为本次实例运行生成的内部认证 Token"""

    data_dir: Path = Field(default=Path("data"), validate_default=True)
    """Instance 数据目录，相对路径以本实例根目录为基准"""

    @field_validator("data_dir")
    @classmethod
    def resolve_data_dir(cls, value: Path) -> Path:
        """从源码位置定位实例根目录"""
        return (Path(__file__).resolve().parents[1] / value).resolve()

    host: str = Field(default="127.0.0.1", min_length=1)
    """NoneBot Driver 监听地址"""

    port: int = Field(default=8080, ge=1, le=65535)
    """NoneBot Driver 监听端口，运行 Instance 由 Manager 注入"""

    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    """NoneBot 日志等级"""

    @model_validator(mode="after")
    def validate_openai(self) -> Self:
        """显式配置模型服务时要求同时提供密钥和模型名"""
        configured = self.model_fields_set.intersection(
            {"openai_base_url", "openai_api_key", "openai_model"}
        )
        if configured and (self.openai_api_key is None or self.openai_model is None):
            raise ValueError("启用模型服务需要同时设置 OPENAI_API_KEY 和 OPENAI_MODEL")
        return self


@cache
def get_instance_settings() -> InstanceSettings:
    """首次读取进程配置，供启动入口与插件共享"""
    return InstanceSettings()  # pyright: ignore[reportCallIssue]
