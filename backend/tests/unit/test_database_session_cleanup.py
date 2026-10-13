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
