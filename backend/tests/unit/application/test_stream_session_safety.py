import asyncio

import pytest

from src.domain.exceptions import InvalidCredentialsError
from src.presentation.routes.trips import _authenticated_stream


async def test_revoked_stream_suppresses_next_event_and_closes_source():
    valid = True
    closed = False
    async def check():
        if not valid:
            raise InvalidCredentialsError('revoked')
    async def events():
        nonlocal closed
        try:
            yield 'first'
            yield 'secret'
        finally:
            closed = True
    stream = _authenticated_stream(events(), check)
    assert await anext(stream) == 'first'
    valid = False
    with pytest.raises(StopAsyncIteration):
        await anext(stream)
    assert closed

async def test_idle_stream_checks_session_within_interval():
    calls = 0
    async def check():
        nonlocal calls
        calls += 1
        if calls > 1:
            raise InvalidCredentialsError('revoked')
    async def events():
        await asyncio.Event().wait()
        yield 'secret'
    stream = _authenticated_stream(events(), check, interval=0.01)
    with pytest.raises(StopAsyncIteration):
        await asyncio.wait_for(anext(stream), timeout=0.2)
    assert calls == 2

async def test_disconnect_does_not_interrupt_inflight_revalidation_or_source_cleanup():
    import anyio
    import anyio.lowlevel

    calls = 0
    query_finished = False
    source_closed = False

    async def check():
        nonlocal calls, query_finished
        calls += 1
        if calls == 2:
            scope.cancel()
            await anyio.lowlevel.checkpoint()
            query_finished = True

    async def events():
        nonlocal source_closed
        try:
            yield 'terminal'
        finally:
            await anyio.lowlevel.checkpoint()
            source_closed = True

    stream = _authenticated_stream(events(), check)
    with anyio.CancelScope() as scope:
        await anext(stream)
        await stream.aclose()
    assert query_finished, 'SSE disconnect interrupted the database query'
    assert source_closed, 'SSE disconnect interrupted source cleanup'

async def test_slow_source_read_does_not_share_session_with_periodic_auth(monkeypatch):
    from types import SimpleNamespace
    from typing import Any
    from uuid import uuid4

    from src.presentation import dependencies
    from src.presentation.routes import trips as routes

    class Session:
        def __init__(self):
            self.busy = False
            self.closed = False

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            await self.close()

        async def close(self):
            self.closed = True

    source_session = Session()
    auth_sessions = []
    source_started = asyncio.Event()
    source_closed = False
    checks_during_query = 0
    user = SimpleNamespace(id=uuid4())

    def factory():
        session = Session()
        auth_sessions.append(session)
        return session

    class Auth:
        def __init__(self, session):
            self.session = session

        async def get_user_from_token(self, token):
            nonlocal checks_during_query
            assert token == 'access'
            if self.session.busy:
                raise RuntimeError('another operation is in progress')
            if source_started.is_set():
                checks_during_query += 1
                # Revocation must still be checked while the trip query is held.
                raise InvalidCredentialsError('revoked')
            return user

    async def preflight(*args):
        return object()

    async def slow_source(*args):
        nonlocal source_closed
        source_session.busy = True
        source_started.set()
        try:
            await asyncio.Event().wait()
            yield 'secret'
        finally:
            source_session.busy = False
            source_closed = True

    original_wrapper = routes._authenticated_stream
    monkeypatch.setattr(routes, '_authenticated_stream',
                        lambda events, check: original_wrapper(events, check, interval=0.01))
    monkeypatch.setattr(routes, '_status_stream', slow_source)
    monkeypatch.setattr(dependencies, 'AuthUseCases', lambda repo, *args: Auth(repo.session))
    checker_dependencies: dict[str, Any] = {
        'request': SimpleNamespace(cookies={'access_token': 'access'}),
        'auth': SimpleNamespace(password_hasher=object(), token_service=object(), email_sender=object()),
        'factory': factory,
    }
    check = dependencies.get_stream_session_check(**checker_dependencies)
    kwargs: dict[str, Any] = {
        'trip_id': uuid4(), 'check': check,
        'current_user': user, 'trips': SimpleNamespace(get_trip=preflight), 'redis': object(),
    }
    response = await routes.stream_trip_status(**kwargs)
    with pytest.raises(StopAsyncIteration):
        await asyncio.wait_for(anext(aiter(response.body_iterator)), timeout=0.2)
    assert checks_during_query == 1
    assert source_closed and not source_session.busy
    assert len(auth_sessions) == 2
    assert all(session.closed for session in auth_sessions)
