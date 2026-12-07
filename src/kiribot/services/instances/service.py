"""Instance 配置和进程生命周期"""

import asyncio
import json
import socket
import uuid
from collections.abc import AsyncIterator, Callable, Mapping
from contextlib import asynccontextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile

from loguru import logger
from pydantic import ValidationError

from kiribot.clients.process import ProcessClient
from kiribot.models.instances import (
    InstanceConfig,
    InstancesConfig,
    InstanceStatus,
)
from kiribot.services.gateway.parameters import ConnectionParameters
from kiribot.services.internal_auth import InternalAuthService

from .environment import EnvironmentConfigError, InstanceEnvironment
from .placeholders import PreviewResult


class InstanceNotFoundError(KeyError):
    """请求的 Instance 不存在"""


class InstanceAlreadyRunningError(RuntimeError):
    """Instance 已经运行"""


class InstanceNotRunningError(RuntimeError):
    """Instance 当前未运行"""


class InvalidInstanceConfigError(ValueError):
    """Instance 配置无法用于准备或启动"""


class InstanceService:
    """验证 Instance 配置，并确保 Instance 仅由 Manager 创建和回收"""

    def __init__(
        self,
        config: InstancesConfig,
        internal_auth: InternalAuthService,
        manager_host: str,
        manager_port: int,
        process_client: ProcessClient | None = None,
        port_allocator: Callable[[], int] | None = None,
        config_path: Path | None = None,
        log_directory: Path | None = None,
        connection_provider: Callable[[], Mapping[str, ConnectionParameters]] | None = None,
    ) -> None:
        self.log_directory = (log_directory or Path('log')).resolve()
        self.config_path = config_path
        self.config = self._load_config(config_path) if config_path is not None else config
        self.internal_auth = internal_auth
        self.connection_provider = connection_provider or dict
        self._watchers: set[asyncio.Task[None]] = set()
        self.manager_host = manager_host
        self.manager_port = manager_port
        self.process_client = process_client or ProcessClient()
        self._port_allocator = port_allocator or self._allocate_port
        self._processes: dict[str, asyncio.subprocess.Process] = {}
        self._tokens: dict[str, str] = {}
        self._lock = asyncio.Lock()
        self._maintenance: set[str] = set()
        self._preparation_tokens: dict[str, str] = {}
        self._maintenance_tasks: dict[str, asyncio.Task[object]] = {}
        self._closing = False

    @staticmethod
    def _load_config(path: Path) -> InstancesConfig:
        """创建缺失的默认文件并解析配置，错误包含路径及字段位置"""
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            try:
                with path.open('x', encoding='utf-8') as stream:
                    json.dump({}, stream)
            except FileExistsError:
                pass
            content = path.read_text(encoding='utf-8')
        except (OSError, UnicodeError) as error:
            raise ValueError(f'无法读取或创建配置 {path}：{error}') from error
        try:
            return InstancesConfig.model_validate_json(content)
        except ValidationError as error:
            details = '; '.join(
                f'{".".join(map(str, item["loc"])) or "$"}: {item["type"]}'
                for item in error.errors(include_input=False, include_context=False)
            )
            raise ValueError(f'配置 {path} 格式错误：{details}') from None

    @classmethod
    def from_config_file(
        cls,
        path: Path,
        internal_auth: InternalAuthService,
        manager_host: str,
        manager_port: int,
        process_client: ProcessClient | None = None,
        port_allocator: Callable[[], int] | None = None,
        log_directory: Path | None = None,
        connection_provider: Callable[[], Mapping[str, ConnectionParameters]] | None = None,
    ) -> InstanceService:
        return cls(
            InstancesConfig(),
            internal_auth,
            manager_host,
            manager_port,
            process_client,
            port_allocator,
            path.resolve(),
            log_directory,
            connection_provider,
        )

    def list(self) -> list[InstanceStatus]:
        """返回全部 Instance 的最新进程状态"""
        return [self.get(instance_id) for instance_id in self.config.instances]

    def get(self, instance_id: str) -> InstanceStatus:
        """返回一个 Instance 的最新进程状态"""
        instance = self._get_config(instance_id)
        process = self._processes.get(instance_id)
        running = process is not None and process.returncode is None
        if process is not None and not running:
            self._processes.pop(instance_id, None)
            self._revoke_token(self._tokens, instance_id)
        return InstanceStatus(
            instance_id=instance_id,
            name=instance.name,
            running=running,
            pid=process.pid if process is not None and running else None,
            preparing=instance_id in self._maintenance,
        )

    async def start_instance(self, instance_id: str, *, log_path: Path | None = None) -> InstanceStatus:
        """每次启动先执行 Instance 自己的准备脚本，再创建常驻进程"""
        async with self.maintenance(instance_id):
            await self._prepare_and_start(instance_id, log_path=log_path)
        return self.get(instance_id)

    async def stop_instance(self, instance_id: str) -> InstanceStatus:
        """停止一个由当前 Manager 启动的 Instance"""
        async with self._lock:
            return await self._stop_unlocked(instance_id)

    async def restart_instance(self, instance_id: str, *, log_path: Path | None = None) -> InstanceStatus:
        """停止当前进程，重新准备并启动，期间独占该 Instance"""
        async with self.maintenance(instance_id, restart=True):
            await self._prepare_and_start(instance_id, log_path=log_path)
        return self.get(instance_id)

    async def start(self) -> None:
        """启动配置为随 Manager 启动的 Instance"""
        for instance_id, instance in self.config.instances.items():
            if instance.auto_start:
                try:
                    await self.start_instance(instance_id)
                except (
                    InvalidInstanceConfigError,
                    EnvironmentConfigError,
                    OSError,
                ) as error:
                    logger.error('Instance {} 自动启动失败：{}', instance_id, error)

    async def close(self) -> None:
        """取消准备中的操作，并停止全部仍在运行的 Instance"""
        self._closing = True
        tasks = [task for task in self._maintenance_tasks.values() if task is not asyncio.current_task()]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        async with self._lock:
            processes = list(self._processes.values())
            self._processes.clear()
            for instance_id in list(self._tokens):
                self._revoke_token(self._tokens, instance_id)
        await asyncio.gather(*(self.process_client.stop(process) for process in processes))
        for task in self._watchers:
            task.cancel()
        await asyncio.gather(*self._watchers, return_exceptions=True)
        await self.internal_auth.drain()

    def _get_config(self, instance_id: str) -> InstanceConfig:
        try:
            return self.config.instances[instance_id]
        except KeyError as error:
            raise InstanceNotFoundError(instance_id) from error

    def _environment(self, instance_id: str) -> InstanceEnvironment:
        """为指定 Instance 创建占位符解析上下文，端口与实例令牌在启动时填入"""
        self._get_config(instance_id)
        return InstanceEnvironment(
            instance_id,
            self.manager_host,
            self.manager_port,
            self.connection_provider(),
        )

    def get_environment(self, instance_id: str) -> dict[str, str]:
        """返回实例环境配置的副本，保留原始占位符"""
        return self._get_config(instance_id).env.copy()

    def preview_environment(self, instance_id: str, value: str) -> list[PreviewResult]:
        """预览完整环境字符串，不生成启动资源"""
        return self._environment(instance_id).preview(value)

    async def replace_environment(self, instance_id: str, env: dict[str, str]) -> None:
        """校验并全量替换指定实例的环境配置，原子写回文件后更新内存，供下次启动使用"""
        async with self._lock:
            if instance_id in self._maintenance:
                raise InvalidInstanceConfigError('Instance 正在部署或准备，请等待完成')
            self._environment(instance_id).compile(env)
            self._update_config(instance_id, {'env': env.copy()})

    def _update_config(self, instance_id: str, changes: dict[str, object]) -> None:
        """保留文件中其他配置，原子写回单个 Instance 的变更"""
        path = self.config_path
        if path is None:
            raise InvalidInstanceConfigError('Instance 配置文件路径未设置')
        config = self._load_config(path)
        if instance_id not in config.instances:
            raise InstanceNotFoundError(instance_id)
        values = config.instances[instance_id].model_dump()
        values.update(changes)
        config.instances[instance_id] = InstanceConfig.model_validate(values)
        self._save_config(config)
        self.config.instances[instance_id] = config.instances[instance_id]

    def _save_config(self, config: InstancesConfig) -> None:
        """以临时文件替换 JSON，写入失败时保留原配置"""
        path = self.config_path
        if path is None:
            raise InvalidInstanceConfigError('Instance 配置文件路径未设置')
        temporary = None
        try:
            with NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent, delete=False) as stream:
                temporary = Path(stream.name)
                stream.write(config.model_dump_json(indent=2, exclude_unset=True) + '\n')
            temporary.replace(path)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)

    async def register(self, instance_id: str, instance: InstanceConfig) -> None:
        """登记已复制的 Instance 及其独立运行配置"""
        async with self._lock:
            if self.config_path is None:
                raise InvalidInstanceConfigError('Instance 配置文件路径未设置')
            config = self._load_config(self.config_path)
            if instance_id in config.instances or instance_id in self.config.instances:
                raise InvalidInstanceConfigError('Instance ID 已登记')
            config.instances[instance_id] = instance
            config = InstancesConfig.model_validate(config.model_dump())
            self._save_config(config)
            self.config.instances[instance_id] = instance

    def configuration(self, instance_id: str) -> InstanceConfig:
        """返回独立配置快照，供准备流程读取"""
        return self._get_config(instance_id).model_copy(deep=True)

    @asynccontextmanager
    async def maintenance(self, instance_id: str, *, restart: bool = False) -> AsyncIterator[None]:
        """为同一 Instance 排他执行部署或准备，其他 Instance 仍可管理"""
        async with self._lock:
            if self._closing:
                raise InvalidInstanceConfigError('Instance 服务正在关闭')
            if instance_id in self._maintenance:
                raise InvalidInstanceConfigError('Instance 正在部署或准备')
            if not restart and instance_id in self.config.instances and self.get(instance_id).running:
                raise InstanceAlreadyRunningError(instance_id)
            task = asyncio.current_task()
            assert task is not None
            self._maintenance_tasks[instance_id] = task
            self._maintenance.add(instance_id)
        try:
            if restart:
                async with self._lock:
                    await self._stop_unlocked(instance_id)
            yield
        finally:
            self._maintenance.discard(instance_id)
            self._maintenance_tasks.pop(instance_id, None)
            token = self._preparation_tokens.pop(instance_id, None)
            if token is not None and self._tokens.get(instance_id) != token:
                self.internal_auth.revoke(token)
            await self.internal_auth.drain()

    def execution_environment(self, instance_id: str, token: str) -> dict[str, str]:
        """为准备和启动统一分配端口、凭据并解析 Instance 环境"""
        context = self._environment(instance_id)
        try:
            return context.build(self._get_config(instance_id).env.copy(), token, self._port_allocator)
        except EnvironmentConfigError as error:
            raise EnvironmentConfigError(f'{instance_id}: {error}') from error

    def preparation_environment(self, instance_id: str) -> dict[str, str]:
        """准备凭据仅在 maintenance 操作期间有效"""
        if instance_id not in self._maintenance:
            raise InvalidInstanceConfigError('Instance 尚未进入准备操作')
        token = self.internal_auth.issue_instance(instance_id)
        self._preparation_tokens[instance_id] = token
        environment = self.execution_environment(instance_id, token)
        return environment

    def runtime_secrets(self, instance_id: str) -> tuple[str, ...]:
        """提供当前运行实际签发的凭据，脱敏不依赖用户选择的变量名"""
        return tuple(
            {
                token
                for token in (self._preparation_tokens.get(instance_id), self._tokens.get(instance_id))
                if token is not None
            }
        )

    def _revoke_token(self, tokens: dict[str, str], instance_id: str) -> None:
        """移除运行记录并立即撤销对应凭据"""
        token = tokens.pop(instance_id, None)
        if token is not None:
            self.internal_auth.revoke(token)

    async def _watch_process(self, instance_id: str, process: asyncio.subprocess.Process, token: str) -> None:
        """自然退出时撤销凭据，不依赖下一次状态查询"""
        await process.wait()
        if self._processes.get(instance_id) is process:
            self._processes.pop(instance_id, None)
            if self._tokens.get(instance_id) == token:
                self._revoke_token(self._tokens, instance_id)
        await self.internal_auth.drain()

    async def run_preparation(
        self,
        instance_id: str,
        environment: dict[str, str],
        log_path: Path | None = None,
    ) -> None:
        """执行本地准备入口，独立超时，失败时返回日志位置"""
        instance = self._get_config(instance_id)
        if not instance.prepare.command:
            return
        if log_path is None:
            self.log_directory.mkdir(parents=True, exist_ok=True)
            log_path = self.log_directory / f'{instance_id}-{uuid.uuid4().hex}.log'
        try:
            await self.process_client.run(
                instance.prepare.command,
                self._instance_directory(instance_id),
                environment,
                log_path,
                instance.prepare.timeout_seconds,
                sensitive_values=self.runtime_secrets(instance_id),
            )
        except TimeoutError as error:
            raise InvalidInstanceConfigError(
                f'Instance {instance_id} 准备超时（{instance.prepare.timeout_seconds} 秒），日志：{log_path}'
            ) from error
        except (RuntimeError, OSError) as error:
            raise InvalidInstanceConfigError(f'Instance {instance_id} 准备失败：{error}，日志：{log_path}') from error

    async def _prepare_and_start(self, instance_id: str, *, log_path: Path | None = None) -> None:
        """持有 Instance 操作占用权，使用同一份环境准备并启动"""
        instance = self._get_config(instance_id)
        self._instance_directory(instance_id)
        token = self.internal_auth.issue_instance(instance_id)
        self._preparation_tokens[instance_id] = token
        environment = self.execution_environment(instance_id, token)
        await self.run_preparation(instance_id, environment, log_path)
        try:
            process = await self.process_client.start(
                instance.command,
                self._instance_directory(instance_id),
                environment,
            )
        except (OSError, ValueError) as error:
            raise InvalidInstanceConfigError(f'Instance {instance_id} 无法创建子进程：{error}') from error
        self._processes[instance_id] = process
        self._tokens[instance_id] = token
        watcher = asyncio.create_task(self._watch_process(instance_id, process, token))
        self._watchers.add(watcher)
        watcher.add_done_callback(self._watchers.discard)

    async def _stop_unlocked(self, instance_id: str) -> InstanceStatus:
        self._get_config(instance_id)
        process = self._processes.get(instance_id)
        if process is None or process.returncode is not None:
            self._processes.pop(instance_id, None)
            self._revoke_token(self._tokens, instance_id)
            raise InstanceNotRunningError(instance_id)
        await self.process_client.stop(process)
        self._processes.pop(instance_id, None)
        self._revoke_token(self._tokens, instance_id)
        await self.internal_auth.drain()
        return self.get(instance_id)

    @staticmethod
    def _instance_directory(instance_id: str) -> Path:
        """定位手动部署的目录，并校验符号链接的实际目标"""
        root = Path("instances").resolve()
        directory = (root / instance_id).resolve()
        if root not in directory.parents or not directory.is_dir():
            raise InvalidInstanceConfigError(
                f"Instance {instance_id} 需要 instances/ 下已存在的目录: {directory}"
            )
        return directory

    @staticmethod
    def _allocate_port() -> int:
        """在 Instance 启动锁内请求一个当前可用的本地监听端口"""
        with socket.socket() as listener:
            listener.bind(('127.0.0.1', 0))
            return listener.getsockname()[1]
