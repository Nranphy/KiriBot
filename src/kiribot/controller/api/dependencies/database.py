"""HTTP API 使用的数据库事务 Session"""

from collections.abc import AsyncGenerator
from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from kiribot.clients.database import DatabaseClient, get_database_client


async def get_transaction_session(
    database: Annotated[DatabaseClient, Depends(get_database_client)],
) -> AsyncGenerator[AsyncSession]:
    """用于 HTTP API：提供事务 Session，成功时提交、异常时回滚，退出时关闭会话"""
    async with database.transaction() as session:
        yield session


TransactionSession = Annotated[AsyncSession, Depends(get_transaction_session, scope='function')]
