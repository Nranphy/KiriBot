"""统一管理 Manager 与实例的内部凭据及撤销通知"""

import asyncio
import secrets
import uuid
from collections.abc import Callable, Coroutine, Mapping
from functools import lru_cache
from typing import Any, Literal

from kiribot.models.internal_auth import InternalIdentity


class InternalAuthService:
    """凭据只保存在内存中，撤销立即拒绝新请求并通知会话持有方"""

    def __init__(self) -> None:
        self._identities: dict[str, InternalIdentity] = {}
        self._listeners: list[Callable[[str], Coroutine[Any, Any, None]]] = []
        self._tasks: set[asyncio.Task[None]] = set()
        self.manager_token = self._issue('manager', 'manager')

    def _issue(self, kind: Literal['manager', 'instance'], subject_id: str) -> str:
        token = secrets.token_urlsafe(32)
        self._identities[token] = InternalIdentity(kind, subject_id, uuid.uuid4().hex)
        return token

    def issue_instance(self, instance_id: str) -> str:
        """为一次准备或启动签发独立凭据"""
        return self._issue('instance', instance_id)

    def authenticate(self, token: str) -> InternalIdentity | None:
        """返回有效凭据对应的身份"""
        return self._identities.get(token)

    def is_active(self, identity: InternalIdentity) -> bool:
        """在握手完成或处理消息前复核运行是否仍有效"""
        return identity in self._identities.values()

    def authenticate_headers(self, headers: Mapping[str, str]) -> InternalIdentity | None:
        """解析 HTTP Bearer 凭据，协议入口共用此实现"""
        value = next((v for k, v in headers.items() if k.lower() == 'authorization'), '')
        scheme, _, token = value.partition(' ')
        return self.authenticate(token) if scheme.lower() == 'bearer' else None

    def subscribe(self, listener: Callable[[str], Coroutine[Any, Any, None]]) -> None:
        """订阅运行撤销，监听者应关闭对应运行的长连接"""
        if listener not in self._listeners:
            self._listeners.append(listener)

    def revoke(self, token: str) -> None:
        """同步移除凭据，并安排异步会话清理"""
        identity = self._identities.pop(token, None)
        if identity is None:
            return
        for listener in self._listeners:
            task = asyncio.create_task(listener(identity.run_id))
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)

    async def drain(self) -> None:
        """等待已安排的撤销通知完成"""
        while self._tasks:
            await asyncio.gather(*self._tasks)

    async def start(self) -> None:
        """凭据在装配阶段生成，便于配置同进程 Bot"""

    async def close(self) -> None:
        """撤销全部身份并等待会话关闭"""
        for token in list(self._identities):
            self.revoke(token)
        await self.drain()


@lru_cache
def get_internal_auth_service() -> InternalAuthService:
    """提供本次 Manager 运行共享的内部认证服务"""
    return InternalAuthService()
