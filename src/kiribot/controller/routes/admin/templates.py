"""模板部署和 Instance 准备的管理 API"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict

from kiribot.controller.routes.admin.instances import InstanceRequest
from kiribot.models.templates import (
    DeployRequest,
    TemplateConfig,
    TemplateOperation,
)
from kiribot.services.instances import InstanceNotFoundError, InvalidInstanceConfigError
from kiribot.services.templates import get_template_service
from kiribot.services.templates.service import TemplateNotFoundError, TemplateService

router = APIRouter()
Service = Annotated[TemplateService, Depends(get_template_service)]


class OperationRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    operation_id: str


@router.post('/templates/list')
async def list_templates(service: Service) -> dict[str, TemplateConfig]:
    """读取预设、本地及预留 Git 来源的配置列表"""
    return service.list()


@router.post('/templates/deploy', status_code=202)
async def deploy_template(request: DeployRequest, service: Service) -> TemplateOperation:
    """受理部署并返回可轮询的操作 ID"""
    try:
        return service.deploy(request)
    except TemplateNotFoundError as error:
        raise HTTPException(404, '模板不存在') from error
    except InvalidInstanceConfigError as error:
        raise HTTPException(422, str(error)) from error
    except OSError as error:
        raise HTTPException(500, '无法创建部署日志，请检查 log 目录权限') from error


@router.post('/instances/prepare', status_code=202)
async def prepare_instance(request: InstanceRequest, service: Service) -> TemplateOperation:
    """从 Instance 目录和配置运行准备脚本"""
    try:
        return service.prepare(request.instance_id)
    except InstanceNotFoundError as error:
        raise HTTPException(404, 'Instance 不存在') from error
    except InvalidInstanceConfigError as error:
        raise HTTPException(409, str(error)) from error
    except OSError as error:
        raise HTTPException(500, '无法创建准备日志，请检查 log 目录权限') from error


@router.post('/templates/operations/status')
async def operation_status(request: OperationRequest, service: Service) -> TemplateOperation:
    try:
        return service.get_operation(request.operation_id)
    except TemplateNotFoundError as error:
        raise HTTPException(404, '操作不存在或 Manager 已重启，请查看 log 目录') from error


@router.post('/templates/operations/log')
async def operation_log(request: OperationRequest, service: Service) -> dict[str, str]:
    try:
        return {'text': await service.log(request.operation_id)}
    except TemplateNotFoundError as error:
        raise HTTPException(404, '操作不存在或 Manager 已重启，请查看 log 目录') from error
    except OSError as error:
        raise HTTPException(404, '日志不可读取') from error


@router.post('/instances/start/submit', status_code=202)
async def submit_start(request: InstanceRequest, service: Service) -> TemplateOperation:
    """后台准备并启动，返回可查询的操作 ID"""
    try:
        return service.launch(request.instance_id)
    except InstanceNotFoundError as error:
        raise HTTPException(404, 'Instance 不存在') from error
    except InvalidInstanceConfigError as error:
        raise HTTPException(409, str(error)) from error


@router.post('/instances/restart/submit', status_code=202)
async def submit_restart(request: InstanceRequest, service: Service) -> TemplateOperation:
    """后台停止、准备并重新启动，返回可查询的操作 ID"""
    try:
        return service.launch(request.instance_id, restart=True)
    except InstanceNotFoundError as error:
        raise HTTPException(404, 'Instance 不存在') from error
    except InvalidInstanceConfigError as error:
        raise HTTPException(409, str(error)) from error
