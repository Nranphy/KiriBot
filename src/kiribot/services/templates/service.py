"""模板配置、独立代码部署及可查询的后台准备操作"""

import asyncio
import json
import os
import shutil
import uuid
from collections.abc import Awaitable, Callable
from pathlib import Path

from pydantic import ValidationError

from kiribot.models.instances import InstanceConfig
from kiribot.models.templates import (
    DeployRequest,
    GitSource,
    PresetSource,
    TemplateConfig,
    TemplateOperation,
    TemplatesConfig,
    default_instance_environment,
)
from kiribot.services.instances import InstanceService, InvalidInstanceConfigError


class TemplateNotFoundError(KeyError):
    """模板或操作不存在"""


class TemplateService:
    """加载模板清单，部署任务由 Manager 生命周期持有"""

    def __init__(self, path: Path, instances: InstanceService, root: Path, log_dir: Path) -> None:
        self.root = root.resolve()
        self.log_dir = log_dir.resolve()
        self.config = self._load_config(path)
        self.instances = instances
        self.operations: dict[str, TemplateOperation] = {}
        self._tasks: dict[str, asyncio.Task[None]] = {}
        self._active: set[str] = set()

    @staticmethod
    def _load_config(path: Path) -> TemplatesConfig:
        """只生成和校验配置，实际模板目录与工具在部署时检查"""
        default = {
            'templates': {
                'nonebot2': {
                    'name': 'NoneBot2',
                    'description': '预设 NoneBot2 机器人模板',
                    'source': {'type': 'preset', 'template_name': 'nonebot2'},
                    'prepare': {
                        'command': [
                            'uv',
                            'run',
                            '--no-project',
                            'python',
                            'scripts/prepare.py',
                        ],
                        'timeout_seconds': 600,
                    },
                    'run': {'command': ['uv', 'run', '--locked', 'python', 'src/main.py']},
                    'default_env': {'GATEWAY_URL': '{{{gateway_url:onebot_v11,}}}'},
                }
            }
        }
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            try:
                with path.open('x', encoding='utf-8') as stream:
                    json.dump(default, stream, ensure_ascii=False, indent=2)
                    stream.write('\n')
            except FileExistsError:
                pass
            return TemplatesConfig.model_validate_json(path.read_text(encoding='utf-8'))
        except ValidationError as error:
            details = '; '.join(
                f'{".".join(map(str, item["loc"])) or "$"}: {item["type"]}'
                for item in error.errors(include_input=False, include_context=False)
            )
            raise ValueError(f'配置 {path} 格式错误：{details}') from None
        except (OSError, UnicodeError) as error:
            raise ValueError(f'无法读取或创建配置 {path}：{error}') from error

    async def start(self) -> None:
        """模板配置已加载，启动时无需检查来源目录"""

    async def close(self) -> None:
        """取消未完成操作，并等待子进程及复制任务清理"""
        tasks = list(self._tasks.values())
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        for operation in self.operations.values():
            if operation.state in {'pending', 'running'}:
                operation.state = 'cancelled'
                operation.error = 'Manager 已关闭，操作已取消'
        self._active.clear()

    def list(self) -> dict[str, TemplateConfig]:
        """返回模板副本，默认环境由后端合并，未补齐的占位参数保持原文"""
        result = {}
        for template_id, template in self.config.templates.items():
            item = template.model_copy(deep=True)
            item.default_env = default_instance_environment(template.default_env)
            result[template_id] = item
        return result

    def get_operation(self, operation_id: str) -> TemplateOperation:
        try:
            return self.operations[operation_id]
        except KeyError as error:
            raise TemplateNotFoundError(operation_id) from error

    async def log(self, operation_id: str) -> str:
        """仅允许读取已知操作的日志，返回最近 64 KiB"""
        operation = self.get_operation(operation_id)
        path = self.log_dir / Path(operation.log_path).name

        def tail() -> str:
            with path.open('rb') as stream:
                stream.seek(max(0, path.stat().st_size - 65536))
                return stream.read().decode('utf-8', errors='replace')

        return await asyncio.to_thread(tail)

    def deploy(self, request: DeployRequest) -> TemplateOperation:
        """校验部署入口后立即返回操作 ID，长任务在后台执行"""
        try:
            template = self.config.templates[request.template_id].model_copy(deep=True)
        except KeyError as error:
            raise TemplateNotFoundError(request.template_id) from error
        if isinstance(template.source, GitSource):
            raise InvalidInstanceConfigError('Git 来源暂不支持部署')
        if request.instance_id in self.instances.config.instances:
            raise InvalidInstanceConfigError('Instance ID 已登记')
        return self._submit(
            request.instance_id,
            lambda operation: self._deploy(request, template, operation),
        )

    def prepare(self, instance_id: str) -> TemplateOperation:
        """从 Instance 自己保存的配置和脚本重新准备"""
        self.instances.configuration(instance_id)
        if self.instances.get(instance_id).running:
            raise InvalidInstanceConfigError('请先停止 Instance 再执行准备')
        return self._submit(instance_id, self._prepare)

    def _submit(
        self,
        instance_id: str,
        action: Callable[[TemplateOperation], Awaitable[None]],
    ) -> TemplateOperation:
        if instance_id in self._active:
            raise InvalidInstanceConfigError('Instance 正在部署或准备')
        operation_id = uuid.uuid4().hex
        self.log_dir.mkdir(parents=True, exist_ok=True)
        path = self.log_dir / f'{operation_id}.log'
        with path.open('x', encoding='utf-8') as stream:
            stream.write(f'Instance {instance_id}\n')
        operation = TemplateOperation(
            operation_id=operation_id,
            instance_id=instance_id,
            log_path=str(path.relative_to(self.root)) if path.is_relative_to(self.root) else str(path),
        )
        self.operations[operation_id] = operation
        self._active.add(instance_id)
        task = asyncio.create_task(self._execute(operation, action))
        self._tasks[operation_id] = task
        task.add_done_callback(lambda _: self._tasks.pop(operation_id, None))
        return operation

    async def _execute(
        self,
        operation: TemplateOperation,
        action: Callable[[TemplateOperation], Awaitable[None]],
    ) -> None:
        operation.state = 'running'
        try:
            await action(operation)
        except asyncio.CancelledError:
            operation.state = 'cancelled'
            operation.error = 'Manager 关闭，操作已取消，可重新准备已登记的 Instance'
            raise
        except (ValueError, RuntimeError, OSError, KeyError) as error:
            operation.state = 'failed'
            operation.error = (
                str(error) if isinstance(error, (ValueError, RuntimeError, OSError)) else '操作失败，请检查日志'
            )
        else:
            operation.state = 'succeeded'
            operation.stage = '完成'
        finally:
            self._active.discard(operation.instance_id)
            with (self.log_dir / Path(operation.log_path).name).open('a', encoding='utf-8') as stream:
                stream.write(f'\n{operation.state}: {operation.error or operation.stage}\n')

    def _source_directory(self, template: TemplateConfig) -> Path:
        source = template.source
        if isinstance(source, GitSource):
            raise InvalidInstanceConfigError('Git 来源暂不支持部署')
        if isinstance(source, PresetSource):
            directory = self.root / 'templates' / source.template_name
            resolved = directory.resolve()
            if not resolved.is_relative_to((self.root / 'templates').resolve()):
                raise InvalidInstanceConfigError('预设模板目录超出 templates 范围')
        else:
            directory = self.root / source.path
        if not directory.is_dir():
            raise InvalidInstanceConfigError('模板来源目录不存在')
        return directory.resolve()

    @staticmethod
    def _copy(source: Path, destination: Path) -> None:
        """复制独立源码，排除 Git 元数据并限制符号链接在来源目录内"""
        for root, dirs, files in os.walk(source, followlinks=False):
            dirs[:] = [name for name in dirs if name != '.git']
            for name in dirs + files:
                path = Path(root) / name
                if name == '.git' or not path.is_symlink():
                    continue
                target = path.resolve()
                if (
                    Path(os.readlink(path)).is_absolute()
                    or not target.is_relative_to(source)
                    or not target.exists()
                    or '.git' in target.relative_to(source).parts
                ):
                    raise InvalidInstanceConfigError(f'模板包含无法独立复制的符号链接：{path.relative_to(source)}')
        shutil.copytree(source, destination, symlinks=True, ignore=shutil.ignore_patterns('.git'))

    async def _deploy(
        self,
        request: DeployRequest,
        template: TemplateConfig,
        operation: TemplateOperation,
    ) -> None:
        async with self.instances.maintenance(request.instance_id):
            operation.stage = '复制模板'
            source = self._source_directory(template)
            directory = self.root / 'instances' / request.instance_id
            if directory.exists() or directory.is_symlink():
                raise InvalidInstanceConfigError('目标 Instance 目录已存在')
            if directory.resolve().is_relative_to(source):
                raise InvalidInstanceConfigError('Instance 目标目录不能位于模板来源目录中')
            if not directory.resolve().is_relative_to(self.root / 'instances'):
                raise InvalidInstanceConfigError('Instance 目标目录超出 instances 范围')
            if shutil.which('git') is None:
                raise InvalidInstanceConfigError('部署需要安装 Git')
            copy_task = asyncio.create_task(asyncio.to_thread(self._copy, source, directory))
            try:
                await asyncio.shield(copy_task)
            except asyncio.CancelledError:
                await copy_task
                raise
            preparation = template.prepare.model_copy(deep=True)
            if request.prepare_timeout_seconds is not None:
                preparation.timeout_seconds = request.prepare_timeout_seconds
            instance = InstanceConfig(
                name=request.name,
                command=template.run.command.copy(),
                auto_start=request.auto_start,
                env=(
                    request.env.copy()
                    if request.env is not None
                    else default_instance_environment(template.default_env)
                ),
                prepare=preparation,
                template_id=request.template_id,
            )
            await self.instances.register(request.instance_id, instance)
            await self._prepare_files(operation, run_prepare=not request.start)
        if request.start:
            operation.stage = '启动 Instance'
            await self.instances.start_instance(request.instance_id, log_path=self._log_path(operation))

    async def _prepare(self, operation: TemplateOperation) -> None:
        async with self.instances.maintenance(operation.instance_id):
            await self._prepare_files(operation)

    def _log_path(self, operation: TemplateOperation) -> Path:
        return self.log_dir / Path(operation.log_path).name

    async def _prepare_files(self, operation: TemplateOperation, *, run_prepare: bool = True) -> None:
        instance_id = operation.instance_id
        directory = self.instances._instance_directory(instance_id)
        environment = self.instances.preparation_environment(instance_id)
        log_path = self.log_dir / Path(operation.log_path).name
        operation.stage = '初始化 Git'
        if not (directory / '.git').exists():
            git_environment = {key: value for key, value in environment.items() if not key.upper().startswith('GIT_')}
            await self.instances.process_client.run(
                ['git', 'init', '--quiet'],
                directory,
                git_environment,
                log_path,
                60,
                sensitive_values=self.instances.runtime_secrets(instance_id),
            )
        if run_prepare:
            operation.stage = '运行准备脚本'
            await self.instances.run_preparation(instance_id, environment, log_path)

    def launch(self, instance_id: str, *, restart: bool = False) -> TemplateOperation:
        """后台执行准备与启动，供 WebUI 跟踪长时间准备任务"""
        self.instances.configuration(instance_id)

        async def launch_instance(operation: TemplateOperation) -> None:
            operation.stage = '准备并重启 Instance' if restart else '准备并启动 Instance'
            action = self.instances.restart_instance if restart else self.instances.start_instance
            await action(instance_id, log_path=self._log_path(operation))

        return self._submit(instance_id, launch_instance)
