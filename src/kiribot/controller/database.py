"""HTTP 请求使用的数据库 Session"""

from collections.abc import AsyncGenerator
from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from kiribot.clients.database import DatabaseClient, get_database_client


async def get_session(
    database: Annotated[DatabaseClient, Depends(get_database_client)],
) -> AsyncGenerator[AsyncSession]:
    """提供请求级 Session，事务由 Controller 的业务操作管理"""
    async with database.sessions() as session:
        yield session


DatabaseSession = Annotated[AsyncSession, Depends(get_session)]
