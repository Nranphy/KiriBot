"""Instance HTTP API"""

from dataclasses import asdict
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from kiribot.models.instances import InstanceStatus
from kiribot.services.instances import (
    InstanceNotFoundError,
    InstanceNotRunningError,
    InstanceService,
    InvalidInstanceConfigError,
    get_instance_service,
)
from kiribot.services.instances.environment import EnvironmentConfigError

router = APIRouter()


class InstanceRequest(BaseModel):
    """按 ID 定位待操作的 Instance"""

    model_config = ConfigDict(extra='forbid')

    instance_id: str = Field(min_length=1)


class EnvironmentRequest(InstanceRequest):
    """指定实例的完整环境配置，空字典表示清空该实例的覆盖项"""

    env: dict[str, str]


class PreviewRequest(InstanceRequest):
    """预览完整字符串所需的实例 ID 和原始值"""

    value: str


@router.post('/instances/env/get')
async def get_environment(
    request: InstanceRequest,
    service: Annotated[InstanceService, Depends(get_instance_service)],
) -> EnvironmentRequest:
    """读取指定实例配置的环境变量及原始占位符"""
    try:
        return EnvironmentRequest(
            instance_id=request.instance_id,
            env=service.get_environment(request.instance_id),
        )
    except InstanceNotFoundError as error:
        raise HTTPException(404, 'Instance 不存在') from error


@router.post('/instances/env/update')
async def update_environment(
    request: EnvironmentRequest,
    service: Annotated[InstanceService, Depends(get_instance_service)],
) -> EnvironmentRequest:
    """保存完整的实例环境配置，省略的键会从配置中移除"""
    try:
        await service.replace_environment(request.instance_id, request.env)
    except InstanceNotFoundError as error:
        raise HTTPException(404, 'Instance 不存在') from error
    except (EnvironmentConfigError, InvalidInstanceConfigError) as error:
        raise HTTPException(422, str(error)) from error
    return request


@router.post('/instances/env/preview')
async def preview_environment(
    request: PreviewRequest,
    service: Annotated[InstanceService, Depends(get_instance_service)],
) -> dict[str, list[dict]]:
    """按文本顺序预览所有片段，动态和敏感值不返回真实内容"""
    try:
        value = service.preview_environment(request.instance_id, request.value)
    except InstanceNotFoundError as error:
        raise HTTPException(404, 'Instance 不存在') from error
    except (EnvironmentConfigError, InvalidInstanceConfigError) as error:
        raise HTTPException(422, str(error)) from error
    return {'parts': [asdict(part) for part in value]}


@router.post('/instances/list', response_model=list[InstanceStatus])
async def list_instances(
    service: Annotated[InstanceService, Depends(get_instance_service)],
) -> list[InstanceStatus]:
    return service.list()


@router.post('/instances/status', response_model=InstanceStatus)
async def get_instance_status(
    request: InstanceRequest,
    service: Annotated[InstanceService, Depends(get_instance_service)],
) -> InstanceStatus:
    try:
        return service.get(request.instance_id)
    except InstanceNotFoundError as error:
        raise HTTPException(status_code=404, detail='Instance 不存在') from error


@router.post('/instances/stop', response_model=InstanceStatus)
async def stop_instance(
    request: InstanceRequest,
    service: Annotated[InstanceService, Depends(get_instance_service)],
) -> InstanceStatus:
    try:
        return await service.stop_instance(request.instance_id)
    except InstanceNotFoundError as error:
        raise HTTPException(status_code=404, detail='Instance 不存在') from error
    except InstanceNotRunningError as error:
        raise HTTPException(status_code=409, detail='Instance 未运行') from error
