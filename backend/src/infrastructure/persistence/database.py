import os
import asyncio
from contextlib import asynccontextmanager
from collections.abc import AsyncGenerator

import asyncpg

from src.application.cleanup import finish_cleanup
from src.infrastructure.config import settings
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

DEFAULT_URL = "postgresql+asyncpg://tripilot:tripilot@localhost:5432/tripilot_dev"

_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker[AsyncSession] | None = None


class BoundedAsyncpgConnection(asyncpg.Connection):
    async def close(self, *, timeout=None):
        # asyncpg's protocol waits for cancellation acknowledgment *before*
        # starting its close timeout. Bound the complete close instead.
        async with asyncio.timeout(settings.database_pool_timeout_seconds if timeout is None else timeout):
            await super().close(timeout=timeout)


def get_engine() -> AsyncEngine:
    global _engine
    if _engine is None:
        from src.infrastructure.config import settings
        _engine = create_async_engine(os.getenv("DATABASE_URL", DEFAULT_URL),
            pool_size=settings.database_pool_size, max_overflow=0,
            pool_timeout=settings.database_pool_timeout_seconds,
            connect_args={"timeout": settings.database_pool_timeout_seconds,
                          "command_timeout": settings.database_pool_timeout_seconds,
                          "connection_class": BoundedAsyncpgConnection})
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
        await close_session(session)


async def close_session(session, timeout_seconds=None):
    timeout_seconds = timeout_seconds or settings.database_pool_timeout_seconds
    try:
        await finish_cleanup(session.close(), timeout_seconds)
    except TimeoutError:
        # A cancellation acknowledgment from a paused server is not required to
        # retire an unusable pooled connection. Invalidate instead of returning it.
        await finish_cleanup(session.invalidate(), timeout_seconds)


@asynccontextmanager
async def bounded_session(factory=None, *, timeout_seconds=None):
    """Bound the entire short DB await, including failure rollback and cleanup."""
    factory = factory or get_session_factory()
    timeout_seconds = timeout_seconds or settings.database_pool_timeout_seconds
    session = factory()
    try:
        async with asyncio.timeout(timeout_seconds):
            yield session
    finally:
        await close_session(session, timeout_seconds)


async def dispose_database() -> None:
    global _engine, _session_factory
    if _engine is not None:
        await _engine.dispose()
    _engine, _session_factory = None, None
