"""用户和群聊自动记录业务服务"""

from sqlalchemy.ext.asyncio import AsyncSession

from kiribot.clients.database import UserRepository
from kiribot.models.users import UserObservation


class UserService:
    """在调用方事务中维护用户、平台身份和群聊信息"""

    async def start(self) -> None:
        """参与统一启动流程，当前无需打开额外运行资源"""

    async def close(self) -> None:
        """参与统一关闭流程，当前无需释放额外运行资源"""

    async def record(self, session: AsyncSession, observation: UserObservation) -> None:
        """复用本次操作的 Session，由调用方提交或回滚"""
        await UserRepository(session).record(observation)
