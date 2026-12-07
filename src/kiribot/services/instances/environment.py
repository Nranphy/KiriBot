"""Instance 环境继承、过滤、占位符编译和运行时合并"""

import os
from collections.abc import Callable, Mapping
from types import MappingProxyType

from kiribot.services.gateway.parameters import ConnectionParameters

from .placeholders import (
    Call,
    EnvironmentConfigError,
    Evaluator,
    PreviewContext,
    PreviewResult,
    RunContext,
    Segment,
    compile_template,
    environment_key,
    preview_template,
    validate_template,
)


def inherited_environment() -> Mapping[str, str]:
    """读取一次继承环境，过滤管理员凭据并冻结副本"""
    values = {environment_key(k): v for k, v in os.environ.items()}
    values.pop(environment_key('KIRIBOT_ADMIN_TOKEN'), None)
    return MappingProxyType(values)


class InstanceEnvironment:
    """每次操作持有独立快照，保存和预览不分配运行资源"""

    def __init__(
        self,
        instance_id: str,
        manager_host: str,
        manager_port: int,
        connections: Mapping[str, ConnectionParameters],
    ) -> None:
        self.context = PreviewContext(
            instance_id,
            manager_host,
            manager_port,
            inherited_environment(),
            MappingProxyType(dict(connections)),
        )

    def compile(self, configured: dict[str, str]) -> dict[str, tuple[Segment, ...]]:
        """编译整份环境，错误只暴露变量名与字符位置"""
        compiled = {}
        for name, value in configured.items():
            if not name or "=" in name or "\0" in name or "\0" in value:
                raise EnvironmentConfigError('环境变量名称或值无效')
            try:
                parts = compile_template(value)
                validate_template(parts, self.context)
                compiled[environment_key(name)] = parts
            except EnvironmentConfigError as error:
                raise EnvironmentConfigError(f'{name}: {error}') from error
        return compiled

    def preview(self, value: str) -> list[PreviewResult]:
        """预览完整字符串中的全部片段"""
        return preview_template(compile_template(value), self.context)

    def build(self, configured: dict[str, str], token: str, allocate_port: Callable[[], int]) -> dict[str, str]:
        """先校验全部变量，仅在需要时分配一次端口，然后统一求值"""
        compiled = self.compile(configured)
        needs_port = any(
            isinstance(p.value, Call) and p.value.name == 'port' for parts in compiled.values() for p in parts
        )
        context = RunContext(
            self.context.instance_id,
            self.context.manager_host,
            self.context.manager_port,
            self.context.inherited_env,
            self.context.connections,
            token,
            allocate_port() if needs_port else None,
        )
        evaluator = Evaluator(context)
        environment = dict(context.inherited_env)
        for name, parts in compiled.items():
            environment[name] = evaluator.render(parts)
        return environment
