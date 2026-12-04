"""Instance Web 与 Bot 管理入口"""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from nonebot.params import Depends as NoneBotDepends
from nonebot_plugin_alconna import (
    Alconna,
    AlconnaMatch,
    Args,
    Match,
    Subcommand,
    UniMessage,
    on_alconna,
)
from pydantic import BaseModel, ConfigDict, Field

from kiribot.controller.admin.dependencies import depend_superadmin
from kiribot.models.instances import InstanceStatus
from kiribot.services.instances import (
    InstanceAlreadyRunningError,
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
    """预览单个占位符所需的实例 ID、方法名和参数"""

    method: str
    args: list[str]


@router.post('/instances/env/get')
async def get_environment(
    request: InstanceRequest,
    service: Annotated[InstanceService, Depends(get_instance_service)],
) -> EnvironmentRequest:
    """读取指定实例配置的环境变量及原始占位符"""
    try:
        return EnvironmentRequest(instance_id=request.instance_id, env=service.get_environment(request.instance_id))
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
) -> dict[str, str | None]:
    """预览尚未保存的占位符，对启动时才生成的值返回 generated_at_start 状态"""
    try:
        value = service.preview_environment(request.instance_id, request.method, request.args)
    except InstanceNotFoundError as error:
        raise HTTPException(404, 'Instance 不存在') from error
    except (EnvironmentConfigError, InvalidInstanceConfigError) as error:
        raise HTTPException(422, str(error)) from error
    if value is None:
        return {'value': None, 'status': 'generated_at_start'}
    return {'value': value}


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


@router.post('/instances/start', response_model=InstanceStatus)
async def start_instance(
    request: InstanceRequest,
    service: Annotated[InstanceService, Depends(get_instance_service)],
) -> InstanceStatus:
    try:
        return await service.start_instance(request.instance_id)
    except (EnvironmentConfigError, InvalidInstanceConfigError) as error:
        raise HTTPException(422, str(error)) from error
    except InstanceNotFoundError as error:
        raise HTTPException(status_code=404, detail='Instance 不存在') from error
    except OSError as error:
        raise HTTPException(422, f'Instance 启动失败：{error}') from error
    except InstanceAlreadyRunningError as error:
        raise HTTPException(status_code=409, detail='Instance 已经运行') from error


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


@router.post('/instances/restart', response_model=InstanceStatus)
async def restart_instance(
    request: InstanceRequest,
    service: Annotated[InstanceService, Depends(get_instance_service)],
) -> InstanceStatus:
    try:
        return await service.restart_instance(request.instance_id)
    except OSError as error:
        raise HTTPException(422, f'Instance 启动失败：{error}') from error
    except (EnvironmentConfigError, InvalidInstanceConfigError) as error:
        raise HTTPException(422, str(error)) from error
    except InstanceNotFoundError as error:
        raise HTTPException(status_code=404, detail='Instance 不存在') from error
    except InstanceNotRunningError as error:
        raise HTTPException(status_code=409, detail='Instance 未运行') from error


instance_command = on_alconna(
    Alconna(
        'instance',
        Subcommand('list'),
        Subcommand('status', Args['instance_id', str]),
        Subcommand('start', Args['instance_id', str]),
        Subcommand('stop', Args['instance_id', str]),
        Subcommand('restart', Args['instance_id', str]),
    ),
    use_cmd_start=True,
)


@instance_command.assign('$main')
async def handle_instance_help(
    _permission: None = NoneBotDepends(depend_superadmin),
) -> None:
    """提示 Instance 命令的可用操作"""
    await UniMessage.text('请使用 instance list，或指定 status/start/stop/restart 和 Instance ID').finish()


@instance_command.assign('list')
async def handle_instance_list(
    _permission: None = NoneBotDepends(depend_superadmin),
) -> None:
    """列出 Instance 状态"""
    service = get_instance_service()
    statuses = service.list()
    message = '\n'.join(f'{status.instance_id}: {"运行中" if status.running else "已停止"}' for status in statuses)
    await UniMessage.text(message or '没有配置 Instance').finish()


@instance_command.assign('status')
async def handle_instance_status(
    instance_id: Match[str] = AlconnaMatch('instance_id'),
    _permission: None = NoneBotDepends(depend_superadmin),
) -> None:
    """查询指定 Instance 状态"""
    service = get_instance_service()
    try:
        status = service.get(instance_id.result)
    except InstanceNotFoundError:
        await UniMessage.text('Instance 不存在').finish()
        return
    state = '运行中' if status.running else '已停止'
    pid = f'，PID {status.pid}' if status.pid is not None else ''
    await UniMessage.text(f'Instance {status.instance_id}：{state}{pid}').finish()


@instance_command.assign('start')
async def handle_instance_start(
    instance_id: Match[str] = AlconnaMatch('instance_id'),
    _permission: None = NoneBotDepends(depend_superadmin),
) -> None:
    """启动指定 Instance"""
    await _change_instance('start', instance_id.result)


@instance_command.assign('stop')
async def handle_instance_stop(
    instance_id: Match[str] = AlconnaMatch('instance_id'),
    _permission: None = NoneBotDepends(depend_superadmin),
) -> None:
    """停止指定 Instance"""
    await _change_instance('stop', instance_id.result)


@instance_command.assign('restart')
async def handle_instance_restart(
    instance_id: Match[str] = AlconnaMatch('instance_id'),
    _permission: None = NoneBotDepends(depend_superadmin),
) -> None:
    """重启指定 Instance"""
    await _change_instance('restart', instance_id.result)


async def _change_instance(
    action: Literal['start', 'stop', 'restart'],
    instance_id: str,
) -> None:
    service = get_instance_service()
    operation = {
        'start': service.start_instance,
        'stop': service.stop_instance,
        'restart': service.restart_instance,
    }[action]
    try:
        status = await operation(instance_id)
    except InstanceNotFoundError:
        await UniMessage.text('Instance 不存在').finish()
        return
    except InstanceAlreadyRunningError:
        await UniMessage.text('Instance 已经运行').finish()
        return
    except InstanceNotRunningError:
        await UniMessage.text('Instance 未运行').finish()
        return
    except (InvalidInstanceConfigError, EnvironmentConfigError, OSError) as error:
        await UniMessage.text(f'Instance 操作失败：{error}').finish()
        return
    state = {
        'start': '已启动',
        'stop': '已停止',
        'restart': '已重启',
    }[action]
    await UniMessage.text(f'Instance {status.instance_id} {state}').finish()
