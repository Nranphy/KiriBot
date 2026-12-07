"""模板来源、部署请求与后台操作状态"""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from kiribot.models.instances import (
    Command,
    InstanceConfig,
    InstancesConfig,
    PreparationConfig,
)


class PresetSource(BaseModel):
    """通过名称定位当前项目仓库中的官方模板"""

    model_config = ConfigDict(extra='forbid')
    type: Literal['preset']
    template_name: str = Field(pattern=r'^[A-Za-z0-9_-]+$')


class LocalSource(BaseModel):
    """本地目录，相对路径以项目根目录为基准"""

    model_config = ConfigDict(extra='forbid')
    type: Literal['local']
    path: str = Field(min_length=1)


class GitSource(BaseModel):
    """预留 Git 来源，部署阶段报告尚不支持"""

    model_config = ConfigDict(extra='forbid')
    type: Literal['git']
    url: str = Field(min_length=1)


class RunConfig(BaseModel):
    model_config = ConfigDict(extra='forbid')
    command: Command


class TemplateConfig(BaseModel):
    """创建 Instance 时复制的来源和运行配置"""

    model_config = ConfigDict(extra='forbid')
    name: str = Field(min_length=1)
    description: str = ''
    source: Annotated[PresetSource | LocalSource | GitSource, Field(discriminator='type')]
    prepare: PreparationConfig = Field(default_factory=PreparationConfig)
    run: RunConfig
    default_env: dict[str, str] = Field(default_factory=dict)


class TemplatesConfig(BaseModel):
    model_config = ConfigDict(extra='forbid')
    templates: dict[str, TemplateConfig] = Field(default_factory=dict)


def default_instance_environment(template_env: dict[str, str]) -> dict[str, str]:
    """仅创建时提供预设，用户显式提交的 env 不再合并默认项"""
    return {
        'HOST': '127.0.0.1',
        'PORT': '{{{port}}}',
        'KIRIBOT_INSTANCE_TOKEN': '{{{instance_token}}}',
        **template_env,
    }


class DeployRequest(BaseModel):
    """从选定模板创建本地 Instance，默认完成准备后保持停止"""

    model_config = ConfigDict(extra='forbid')
    template_id: str = Field(min_length=1)
    instance_id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    env: dict[str, str] | None = None
    auto_start: bool = False
    start: bool = False
    prepare_timeout_seconds: int | None = Field(default=None, gt=0)

    @model_validator(mode='after')
    def validate_id(self) -> DeployRequest:
        InstancesConfig(
            instances={
                self.instance_id: InstanceConfig(
                    name=self.name,
                    command=['placeholder'],
                )
            }
        )
        return self


class TemplateOperation(BaseModel):
    """后台操作状态，详细输出写入项目 log 目录"""

    operation_id: str
    instance_id: str
    state: Literal['pending', 'running', 'succeeded', 'failed', 'cancelled'] = 'pending'
    stage: str = '等待执行'
    log_path: str
    error: str | None = None
