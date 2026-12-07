"""环境变量占位符的语法、函数、预览与单次运行求值"""

from abc import ABC, abstractmethod
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Literal

from kiribot.infra.network import local_url_host
from kiribot.services.gateway.parameters import ConnectionParameters


class EnvironmentConfigError(ValueError):
    """环境配置或占位符调用无效，错误不包含原始环境值"""


@dataclass(frozen=True)
class Call:
    """规范化后的函数调用，可作为单次求值缓存键"""

    name: str
    args: tuple[str, ...] = ()


@dataclass(frozen=True)
class Segment:
    """带字符位置的普通文本或函数调用"""

    value: str | Call
    offset: int


@dataclass(frozen=True)
class PreviewResult:
    """函数预览，动态资源不在预览期间生成"""

    value: str | None = None
    status: Literal['resolved', 'generated_at_start'] = 'resolved'
    sensitive: bool = False


@dataclass(frozen=True)
class PreviewContext:
    """同一轮校验和预览共享的只读配置快照"""

    instance_id: str
    manager_host: str
    manager_port: int
    inherited_env: Mapping[str, str]
    connections: Mapping[str, ConnectionParameters]


@dataclass(frozen=True)
class RunContext(PreviewContext):
    """一次准备和启动共享的运行资源，函数不得自行重新分配"""

    instance_token: str
    port: int | None


class PlaceholderFunction(ABC):
    """所有占位函数遵循同一校验、运行求值和预览接口"""

    @abstractmethod
    def validate(self, context: PreviewContext, args: tuple[str, ...]) -> None:
        """检查参数和配置引用，不分配资源"""

    @abstractmethod
    def resolve(self, context: RunContext, args: tuple[str, ...]) -> str:
        """从同一次运行上下文取得结果"""

    @abstractmethod
    def preview(self, context: PreviewContext, args: tuple[str, ...]) -> PreviewResult:
        """预览已知值，或标记启动时生成的值"""


class NoArgumentsFunction(PlaceholderFunction):
    """无参数函数共享参数检查"""

    def validate(self, context: PreviewContext, args: tuple[str, ...]) -> None:
        if args:
            raise EnvironmentConfigError('此占位符不接受参数')


class PortFunction(NoArgumentsFunction):
    """读取本次运行统一分配的端口"""

    def resolve(self, context: RunContext, args: tuple[str, ...]) -> str:
        if context.port is None:
            raise EnvironmentConfigError('运行上下文尚未分配端口')
        return str(context.port)

    def preview(self, context: PreviewContext, args: tuple[str, ...]) -> PreviewResult:
        return PreviewResult(status='generated_at_start')


class InstanceTokenFunction(NoArgumentsFunction):
    """取得本次运行的内部认证凭据"""

    def resolve(self, context: RunContext, args: tuple[str, ...]) -> str:
        return context.instance_token

    def preview(self, context: PreviewContext, args: tuple[str, ...]) -> PreviewResult:
        return PreviewResult(status='generated_at_start', sensitive=True)


class InstanceIdFunction(NoArgumentsFunction):
    """取得当前实例标识"""

    def resolve(self, context: RunContext, args: tuple[str, ...]) -> str:
        return context.instance_id

    def preview(self, context: PreviewContext, args: tuple[str, ...]) -> PreviewResult:
        return PreviewResult(context.instance_id)


class ManagerUrlFunction(NoArgumentsFunction):
    """取得当前 Manager 地址"""

    def resolve(self, context: RunContext, args: tuple[str, ...]) -> str:
        return self._url(context)

    def preview(self, context: PreviewContext, args: tuple[str, ...]) -> PreviewResult:
        return PreviewResult(self._url(context))

    @staticmethod
    def _url(context: PreviewContext) -> str:
        return f'http://{local_url_host(context.manager_host)}:{context.manager_port}'


class EnvFunction(PlaceholderFunction):
    """读取继承环境快照，不引用其他待解析的配置项"""

    def validate(self, context: PreviewContext, args: tuple[str, ...]) -> None:
        if len(args) != 1 or environment_key(args[0]) not in context.inherited_env:
            raise EnvironmentConfigError('env 需要一个存在的继承环境变量名')

    def resolve(self, context: RunContext, args: tuple[str, ...]) -> str:
        return context.inherited_env[environment_key(args[0])]

    def preview(self, context: PreviewContext, args: tuple[str, ...]) -> PreviewResult:
        # 任意继承变量都可能包含凭据，预览只标记，不泄漏原值。
        return PreviewResult(sensitive=True)


class GatewayUrlFunction(PlaceholderFunction):
    """只在占位符求值边界检查连接引用，不要求连接在线"""

    def validate(self, context: PreviewContext, args: tuple[str, ...]) -> None:
        if len(args) != 2:
            raise EnvironmentConfigError('gateway_url 需要协议和连接名两个参数')
        protocol, name = args
        connection = context.connections.get(name)
        if connection is None or connection.protocol != protocol:
            raise EnvironmentConfigError('Gateway 连接不存在或协议不匹配')
        if protocol not in ('onebot_v11', 'satori'):
            raise EnvironmentConfigError('尚不支持此连接协议')

    def resolve(self, context: RunContext, args: tuple[str, ...]) -> str:
        return self._url(context, args)

    def preview(self, context: PreviewContext, args: tuple[str, ...]) -> PreviewResult:
        return PreviewResult(self._url(context, args))

    @staticmethod
    def _url(context: PreviewContext, args: tuple[str, ...]) -> str:
        return context.connections[args[1]].url(
            context.manager_host, context.manager_port, context.instance_id, args[1]
        )


FUNCTIONS: Mapping[str, PlaceholderFunction] = {
    'port': PortFunction(),
    'instance_token': InstanceTokenFunction(),
    'instance_id': InstanceIdFunction(),
    'manager_url': ManagerUrlFunction(),
    'env': EnvFunction(),
    'gateway_url': GatewayUrlFunction(),
}


def environment_key(name: str) -> str:
    """Windows 环境变量名忽略大小写"""
    import os

    return name.upper() if os.name == 'nt' else name


def compile_template(value: str) -> tuple[Segment, ...]:
    """单次扫描文本，拒绝嵌套、缺失边界和空调用，不递归解析结果"""
    parts: list[Segment] = []
    cursor = 0
    while cursor < len(value):
        start = value.find('{{{', cursor)
        end = value.find('}}}', cursor)
        if end >= 0 and (start < 0 or end < start):
            raise EnvironmentConfigError(f'字符 {end}：孤立的占位符结束标记')
        if start < 0:
            parts.append(Segment(value[cursor:], cursor))
            break
        if start > cursor:
            parts.append(Segment(value[cursor:start], cursor))
        if end < 0:
            raise EnvironmentConfigError(f'字符 {start}：占位符未闭合')
        nested = value.find('{{{', start + 3, end)
        if nested >= 0:
            raise EnvironmentConfigError(f'字符 {nested}：不支持嵌套占位符')
        body = value[start + 3 : end]
        name, colon, arguments = body.partition(':')
        args = tuple(arg.strip() for arg in arguments.split(',')) if colon else ()
        call = Call(name.strip(), args)
        if not call.name:
            raise EnvironmentConfigError(f'字符 {start}：函数名为空')
        parts.append(Segment(call, start))
        cursor = end + 3
    return tuple(parts)


def function_for(call: Call) -> PlaceholderFunction:
    """通过显式注册表查找函数，不执行用户代码"""
    function = FUNCTIONS.get(call.name)
    if function is None:
        raise EnvironmentConfigError('未知的占位符函数')
    return function


def validate_template(parts: tuple[Segment, ...], context: PreviewContext) -> None:
    """共享保存、预览和运行时的调用校验"""
    for part in parts:
        if isinstance(part.value, Call):
            try:
                for index, argument in enumerate(part.value.args, start=1):
                    if not argument:
                        raise EnvironmentConfigError(f'第 {index} 个参数为空，请补齐后再使用')
                function_for(part.value).validate(context, part.value.args)
            except EnvironmentConfigError as error:
                raise EnvironmentConfigError(f'字符 {part.offset}：{error}') from error


def preview_template(parts: tuple[Segment, ...], context: PreviewContext) -> list[PreviewResult]:
    """按原顺序返回片段预览，不生成端口或 Token"""
    validate_template(parts, context)
    return [
        function_for(part.value).preview(context, part.value.args)
        if isinstance(part.value, Call)
        else PreviewResult(part.value)
        for part in parts
    ]


@dataclass
class Evaluator:
    """所有环境变量共用一个执行器，缓存只在本次运行内有效"""

    context: RunContext
    results: dict[Call, str] = field(default_factory=dict)

    def render(self, parts: tuple[Segment, ...]) -> str:
        """校验后拼接字符串，返回值不会被当作新模板解释"""
        validate_template(parts, self.context)
        output = []
        for part in parts:
            if isinstance(part.value, str):
                output.append(part.value)
                continue
            call = part.value
            if call not in self.results:
                self.results[call] = function_for(call).resolve(self.context, call.args)
            output.append(self.results[call])
        return ''.join(output)
