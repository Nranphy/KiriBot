"""Instance 环境的继承、占位符解析和覆盖"""

import os
from dataclasses import dataclass, field


class EnvironmentConfigError(ValueError):
    """环境变量配置无效或占位符无法解析"""


def _key(name: str) -> str:
    """Windows 统一使用大写键，其他平台保留变量名的大小写"""
    return name.upper() if os.name == "nt" else name


def _manager_environment() -> dict[str, str]:
    """复制 Manager 的进程环境并移除管理员令牌，供 Instance 继承和引用"""
    environment = {_key(name): value for name, value in os.environ.items()}
    environment.pop(_key("KIRIBOT_ADMIN_TOKEN"), None)
    return environment


@dataclass
class InstanceEnvironment:
    """保存单个 Instance 解析占位符所需的 Manager 环境快照、连接信息和启动参数"""

    connection: str
    gateway_url: str
    gateway_token: str
    manager_url: str
    manager: dict[str, str] = field(default_factory=_manager_environment, repr=False)
    port: str | None = None
    manager_token: str | None = None

    def resolve(self, method: str, args: list[str]) -> str | None:
        """按方法和参数解析占位符，尚未分配的端口或实例令牌返回 None"""
        match method, args:
            case "env", [name] if _key(name) in self.manager:
                return self.manager[_key(name)]
            case "env", [name]:
                raise EnvironmentConfigError(f"Manager 环境变量 {name} 不存在")
            case "connection", ["onebot_v11", connection, attribute] if (
                connection == self.connection
            ):
                if attribute == "url":
                    return self.gateway_url
                if attribute == "token":
                    return self.gateway_token
            case "instance", ["manager_url"]:
                return self.manager_url
            case "instance", ["port"]:
                return self.port
            case "instance", ["manager_token"]:
                return self.manager_token
        raise EnvironmentConfigError("未知的占位符方法、连接或参数")

    def build(self, configured: dict[str, str]) -> dict[str, str]:
        """解析占满整个值的占位符，再按配置顺序将各项覆盖到继承环境的副本上"""
        environment = self.manager.copy()
        for name, value in configured.items():
            if not name or "=" in name or "\0" in name or "\0" in value:
                raise EnvironmentConfigError("环境变量名称或值无效")
            if value.startswith("{{{") and value.endswith("}}}"):
                method, _, arguments = value[3:-3].partition(":")
                try:
                    resolved = self.resolve(method, arguments.split(","))
                except EnvironmentConfigError as error:
                    raise EnvironmentConfigError(f"{name}: {error}") from error
                if resolved is None:  # 校验配置时尚未分配运行期值
                    continue
                value = resolved
            environment[_key(name)] = value
        return environment
