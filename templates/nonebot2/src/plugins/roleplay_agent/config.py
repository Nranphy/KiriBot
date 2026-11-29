"""群聊角色插件配置"""

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class RoleplayAgentSettings(BaseSettings):
    """配置一次群聊任务允许的模型请求轮数"""

    model_config = SettingsConfigDict(env_prefix='ROLEPLAY_AGENT_')
    max_rounds: int = Field(default=4, ge=1)
