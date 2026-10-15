"""SSE disconnect cancellation must not interrupt database session cleanup."""

import anyio
import anyio.lowlevel

from src.infrastructure.persistence import database


async def test_request_cancel_scope_shields_session_cleanup(monkeypatch):
    closed = False

    class Session:
        async def close(self):
            nonlocal closed
            # Like asyncpg rollback/close, cleanup needs a cancellation checkpoint.
            await anyio.lowlevel.checkpoint()
            closed = True

    monkeypatch.setattr(database, "get_session_factory", lambda: Session)
    session = database.get_session()
    await anext(session)
    with anyio.CancelScope() as scope:
        scope.cancel()
        await session.aclose()
    assert closed, "Cancelled SSE request returned without closing its database session"


async def test_close_deadline_invalidates_instead_of_returning_stalled_connection():
    import asyncio
    from unittest.mock import AsyncMock
    close_entered = asyncio.Event()
    class Session:
        def __init__(self):
            self.invalidate = AsyncMock()
        async def close(self):
            close_entered.set()
            await asyncio.Event().wait()
    session = Session()
    await database.close_session(session, timeout_seconds=0.02)
    assert close_entered.is_set()
    session.invalidate.assert_awaited_once()
