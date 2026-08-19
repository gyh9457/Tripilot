import os

# 必须在导入 src.infrastructure.persistence.database 之前设置测试库连接
os.environ["DATABASE_URL"] = os.getenv(
    "DATABASE_URL_TEST",
    "postgresql+asyncpg://tripilot:tripilot@localhost:5432/tripilot_test",
)

import pytest_asyncio
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlmodel import SQLModel

import src.infrastructure.persistence.models  # noqa: F401  注册 SQLModel 表


@pytest_asyncio.fixture
async def db_engine():
    engine = create_async_engine(os.environ["DATABASE_URL"])
    async with engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.create_all)
    yield engine
    async with engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.drop_all)
    await engine.dispose()
