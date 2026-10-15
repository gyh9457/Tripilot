import asyncio
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker

from src.domain.entities.user import User
from src.infrastructure.persistence.user_repository import SQLModelUserRepository


@pytest.fixture(autouse=True)
async def real_capacity_and_process_resources(db_engine, monkeypatch):
    """Each pytest loop owns its real PG permit service and HTTP lifecycle."""
    from src.infrastructure import external_capacity
    from src.infrastructure.persistence.planning_operations import SQLPlanningOperations
    from src.infrastructure.runtime_resources import close_resources
    factory = async_sessionmaker(db_engine, expire_on_commit=False)
    operations = SQLPlanningOperations(factory)
    monkeypatch.setattr(external_capacity, "get_planning_operations", lambda: operations)
    await close_resources()
    try:
        yield
    finally:
        await close_resources()


async def test_quota_first_use_last_slot_and_atomic_rejection(db_engine):
    from src.domain.exceptions import ModelQuotaExceededError
    from src.infrastructure.model_quota import ModelQuota

    factory = async_sessionmaker(db_engine, expire_on_commit=False)
    async with factory() as session:
        user = await SQLModelUserRepository(session).save(User(email='quota@example.com', hashed_password='hashed'))
    services = [ModelQuota(factory, user_limit=3, global_limit=3) for _ in range(2)]
    results = await asyncio.gather(*(services[i % 2].consume(user.id) for i in range(20)), return_exceptions=True)
    assert sum(r is None for r in results) == 3
    assert sum(isinstance(r, ModelQuotaExceededError) for r in results) == 17
    assert (await services[0].usage(user.id))['used'] == 3
    async with factory() as session:
        other = await SQLModelUserRepository(session).save(User(email='other@example.com', hashed_password='hashed'))
    with pytest.raises(ModelQuotaExceededError):
        await services[1].consume(other.id)
    assert (await services[1].usage(other.id))['used'] == 0


async def test_quota_restart_new_day_downlimit_disabled_and_missing(db_engine):
    from src.domain.exceptions import ModelAccountInactiveError, ModelQuotaExceededError
    from src.infrastructure.model_quota import ModelQuota

    factory = async_sessionmaker(db_engine, expire_on_commit=False)
    async with factory() as session:
        user = await SQLModelUserRepository(session).save(User(email='days@example.com', hashed_password='hashed'))
    day = lambda: datetime(2026, 10, 13, 23, 59, tzinfo=UTC)
    await ModelQuota(factory, user_limit=2, global_limit=5, clock=day).consume(user.id)
    restarted = ModelQuota(factory, user_limit=1, global_limit=5, clock=day)
    assert (await restarted.usage(user.id)) == {'used': 1, 'limit': 1, 'remaining': 0, 'reset_at': datetime(2026, 10, 14, tzinfo=UTC)}
    with pytest.raises(ModelQuotaExceededError):
        await restarted.consume(user.id)
    tomorrow = ModelQuota(factory, user_limit=1, global_limit=5, clock=lambda: datetime(2026, 10, 14, tzinfo=UTC))
    await tomorrow.consume(user.id)
    async with factory() as session:
        await SQLModelUserRepository(session).set_active(user.id, False)
    for identity in [user.id, uuid4()]:
        with pytest.raises(ModelAccountInactiveError):
            await tomorrow.consume(identity)


@pytest.mark.parametrize('status', [429, 500])
@pytest.mark.parametrize('kind', ['chat', 'complete'])
async def test_physical_http_failure_is_one_request_and_not_refunded(db_engine, monkeypatch, status, kind):
    import json

    import litellm
    from litellm.exceptions import InternalServerError, RateLimitError

    from src.application.model_actor import model_actor
    from src.infrastructure.llm import client
    from src.infrastructure.model_quota import ModelQuota

    factory = async_sessionmaker(db_engine, expire_on_commit=False)
    async with factory() as session:
        user = await SQLModelUserRepository(session).save(User(email='http@example.com', hashed_password='hashed'))
    quota = ModelQuota(factory, user_limit=10, global_limit=20)
    requests = []

    async def handle(reader, writer):
        headers = await reader.readuntil(b'\r\n\r\n')
        length = next(int(line.split(b':')[1]) for line in headers.split(b'\r\n') if line.lower().startswith(b'content-length:'))
        requests.append(json.loads(await reader.readexactly(length)))
        body = b'{"error":{"message":"fake failure","type":"server_error","code":"server_error"}}'
        writer.write(f'HTTP/1.1 {status} Failure\r\nContent-Type: application/json\r\nContent-Length: {len(body)}\r\nConnection: close\r\n\r\n'.encode() + body)
        await writer.drain()
        writer.close()
        await writer.wait_closed()

    server = await asyncio.start_server(handle, '127.0.0.1', 0)
    port = server.sockets[0].getsockname()[1]
    monkeypatch.setattr(client.settings, 'llm_base_url', f'http://127.0.0.1:{port}/v1')
    monkeypatch.setattr(client, 'acompletion', litellm.acompletion)
    monkeypatch.setattr(client, 'get_model_quota', lambda: quota)
    try:
        with model_actor(user.id):
            for _ in range(2):
                with pytest.raises(RateLimitError if status == 429 else InternalServerError):
                    if kind == 'chat':
                        await client.llm_chat([{'role': 'user', 'content': 'test'}])
                    else:
                        await client.llm_complete('system', 'test')
        assert len(requests) == 2
        assert all(not ({'max_tokens', 'max_completion_tokens', 'max_output_tokens'} & request.keys()) for request in requests)
        assert (await quota.usage(user.id))['used'] == 2
    finally:
        server.close()
        await server.wait_closed()


async def test_quota_global_race_multiple_users_and_disable_linearization(db_engine):
    from sqlalchemy import update
    from sqlmodel import col

    from src.domain.exceptions import ModelAccountInactiveError, ModelQuotaExceededError
    from src.infrastructure.model_quota import ModelQuota
    from src.infrastructure.persistence.models import UserModel
    factory = async_sessionmaker(db_engine, expire_on_commit=False)
    async with factory() as session:
        repo = SQLModelUserRepository(session)
        users = [await repo.save(User(email=f'race{i}@example.com', hashed_password='hash')) for i in range(8)]
    quota = ModelQuota(factory, user_limit=100, global_limit=1)
    results = await asyncio.gather(*(quota.consume(user.id) for user in users), return_exceptions=True)
    assert sum(result is None for result in results) == 1
    assert sum(isinstance(result, ModelQuotaExceededError) for result in results) == 7
    total = 0
    for user in users:
        total += (await quota.usage(user.id))['used']
    assert total == 1
    # Hold the same row lock used by disable; a pending admission must wait,
    # then observe the committed disabled state, even with quota remaining.
    async with factory() as session:
        await session.execute(update(UserModel).where(col(UserModel.id) == users[0].id).values(is_active=False))
        pending = asyncio.create_task(ModelQuota(factory, user_limit=100, global_limit=100).consume(users[0].id))
        await asyncio.sleep(0.05)
        assert not pending.done()
        await session.commit()
    with pytest.raises(ModelAccountInactiveError):
        await pending


async def test_real_usage_http_isolates_actors(db_engine):
    from httpx import ASGITransport, AsyncClient

    from src.infrastructure.model_quota import ModelQuota, get_model_quota
    from src.presentation.app import create_app
    from src.presentation.dependencies import get_current_user
    factory = async_sessionmaker(db_engine, expire_on_commit=False)
    async with factory() as session:
        repo = SQLModelUserRepository(session)
        users = [await repo.save(User(email=f'usage{i}@example.com', hashed_password='hash')) for i in range(2)]
    quota = ModelQuota(factory, user_limit=10, global_limit=100)
    await quota.consume(users[0].id)
    await quota.consume(users[0].id)
    await quota.consume(users[1].id)
    app = create_app()
    app.dependency_overrides[get_model_quota] = lambda: quota
    async with AsyncClient(transport=ASGITransport(app=app), base_url='http://test') as http:
        for user, used in zip(users, [2, 1], strict=True):
            app.dependency_overrides[get_current_user] = lambda user=user: user
            response = await http.get(f'/api/v1/usage/me?user_id={users[1].id}&scope=global')
            assert response.status_code == 200
            body = response.json()
            assert set(body) == {'used', 'limit', 'remaining', 'reset_at'}
            assert body['used'] == used
            assert body['remaining'] == 10 - used
            assert body['reset_at'].endswith('T00:00:00Z')


@pytest.mark.parametrize('failure', [asyncio.CancelledError, TimeoutError])
async def test_supplier_timeout_cancel_not_refunded_and_transaction_released(db_engine, monkeypatch, failure):
    from src.application.model_actor import model_actor
    from src.infrastructure.llm import client
    from src.infrastructure.model_quota import ModelQuota
    factory = async_sessionmaker(db_engine, expire_on_commit=False)
    async with factory() as session:
        user = await SQLModelUserRepository(session).save(User(email='cancel@example.com', hashed_password='hash'))
    quota = ModelQuota(factory, user_limit=3, global_limit=3)
    monkeypatch.setattr(client, 'get_model_quota', lambda: quota)

    async def supplier(**kwargs):
        # A second transaction on the same account/global row can finish while
        # the first supplier call is running; no quota lock survives admission.
        await asyncio.wait_for(quota.consume(user.id), timeout=1)
        raise failure()

    monkeypatch.setattr(client, 'acompletion', supplier)
    with model_actor(user.id), pytest.raises(failure):
        await client.llm_complete('system', 'user')
    assert (await quota.usage(user.id))['used'] == 2


async def test_second_scope_database_fault_rolls_back_both_counters(db_engine):
    from sqlalchemy import event

    from src.domain.exceptions import ModelQuotaUnavailableError
    from src.infrastructure.model_quota import ModelQuota
    factory = async_sessionmaker(db_engine, expire_on_commit=False)
    async with factory() as session:
        user = await SQLModelUserRepository(session).save(User(email='fault@example.com', hashed_password='hash'))
    quota = ModelQuota(factory, user_limit=3, global_limit=3)

    def fail_user_counter(conn, cursor, statement, parameters, context, executemany):
        if 'model_daily_quotas' in statement and 'INSERT' in statement and str(user.id) in parameters:
            raise RuntimeError('private injected database failure')

    event.listen(db_engine.sync_engine, 'before_cursor_execute', fail_user_counter)
    try:
        with pytest.raises(ModelQuotaUnavailableError):
            await quota.consume(user.id)
    finally:
        event.remove(db_engine.sync_engine, 'before_cursor_execute', fail_user_counter)
    assert (await quota.usage(user.id))['used'] == 0
    # The global insert was also rolled back: three new admissions still fit.
    for _ in range(3):
        await quota.consume(user.id)
