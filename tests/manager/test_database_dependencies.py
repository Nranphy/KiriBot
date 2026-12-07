"""验证 API 事务依赖的提交、回滚与响应时机"""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi import FastAPI, HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from kiribot.clients.database import DatabaseClient, get_database_client
from kiribot.controller.api.dependencies.database import TransactionSession


@pytest.mark.asyncio
async def test_api_transaction_commit_and_rollback() -> None:
    database = DatabaseClient("sqlite+aiosqlite:///:memory:")
    async with database.engine.begin() as connection:
        await connection.execute(text("CREATE TABLE entries (value INTEGER)"))
    app = FastAPI()
    app.dependency_overrides[get_database_client] = lambda: database

    @app.post("/write/{fail}")
    async def write(fail: bool, session: TransactionSession) -> dict[str, bool]:
        await session.execute(text("INSERT INTO entries VALUES (1)"))
        if fail:
            raise HTTPException(400, "取消写入")
        return {"ok": True}

    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            assert (await client.post("/write/false")).status_code == 200
            assert (await client.post("/write/true")).status_code == 400
        async with database.sessions() as session:
            assert await session.scalar(text("SELECT COUNT(*) FROM entries")) == 1
    finally:
        await database.close()


@pytest.mark.asyncio
async def test_api_commit_failure_prevents_success_response(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    database = DatabaseClient("sqlite+aiosqlite:///:memory:")
    closed = AsyncMock()

    @asynccontextmanager
    async def failing_transaction() -> AsyncGenerator[AsyncSession]:
        try:
            async with database.sessions() as session:
                yield session
                raise RuntimeError("commit failed")
        finally:
            await closed()

    monkeypatch.setattr(database, "transaction", failing_transaction)
    app = FastAPI()
    app.dependency_overrides[get_database_client] = lambda: database

    @app.post("/write")
    async def write(session: TransactionSession) -> dict[str, bool]:
        return {"ok": True}

    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://test",
        ) as client:
            response = await client.post("/write")
        assert response.status_code == 500
        closed.assert_awaited_once()
    finally:
        await database.close()
