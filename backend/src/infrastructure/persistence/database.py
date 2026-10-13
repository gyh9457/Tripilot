import os
from collections.abc import AsyncGenerator

from anyio import CancelScope
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

DEFAULT_URL = "postgresql+asyncpg://tripilot:tripilot@localhost:5432/tripilot_dev"

_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker[AsyncSession] | None = None


def get_engine() -> AsyncEngine:
    global _engine
    if _engine is None:
        _engine = create_async_engine(os.getenv("DATABASE_URL", DEFAULT_URL))
    return _engine


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    global _session_factory
    if _session_factory is None:
        _session_factory = async_sessionmaker(
            get_engine(), class_=AsyncSession, expire_on_commit=False
        )
    return _session_factory


async def get_session() -> AsyncGenerator[AsyncSession]:
    session = get_session_factory()()
    try:
        yield session
    finally:
        # Streaming disconnects cancel the surrounding AnyIO scope repeatedly.
        # Finish rollback/close before returning this connection to the pool.
        with CancelScope(shield=True):
            await session.close()
