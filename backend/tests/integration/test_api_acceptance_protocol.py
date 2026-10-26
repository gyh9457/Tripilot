"""Dedicated services only; real API/auth/SQL quota/ARQ, fake supplier responses.

Never inherits the application's DB. No paid model, embedding or MCP calls.
This is protocol coverage, not the live Xiamen quality acceptance.
"""
import asyncio
import json
import os
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit
from uuid import UUID, uuid4

import httpx
import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlmodel import SQLModel

from evals.travel_knowledge.api_acceptance import Audit, Budget, Harness, Manifest, Stop


def isolated_urls():
    database = os.environ.get('DATABASE_URL_TEST', '')
    redis = os.environ.get('REDIS_URL_TEST', '')
    if not database or not redis:
        pytest.skip('requires task-owned PostgreSQL 26544/tripilot_test and Redis 26380/15')
    db, cache = urlsplit(database), urlsplit(redis)
    assert db.hostname in {'localhost', '127.0.0.1'} and db.port == 26544 and db.path == '/tripilot_test'
    assert cache.hostname in {'localhost', '127.0.0.1'} and cache.port == 26380 and cache.path == '/15'
    return database, redis


async def test_real_auth_queue_publication_quota_and_exact_cleanup(monkeypatch, tmp_path):
    database, redis_url = isolated_urls()  # MUST precede engine creation/schema work.
    # Supplier transport is faked; host proxy configuration must not initialize SOCKS clients.
    for key in ('ALL_PROXY', 'HTTP_PROXY', 'HTTPS_PROXY', 'all_proxy', 'http_proxy', 'https_proxy'):
        monkeypatch.delenv(key, raising=False)
    from arq.connections import RedisSettings
    from arq.worker import create_worker
    from litellm import ModelResponse
    from redis.asyncio import from_url
    from sqlalchemy import text

    from evals.travel_knowledge import acceptance_bootstrap as bootstrap
    from src.infrastructure.config import settings
    from src.infrastructure.jobs import maintenance, readiness
    from src.infrastructure.jobs.queue import close_queue_pool
    from src.infrastructure.llm import client
    from src.infrastructure.persistence import database as db
    from src.infrastructure.persistence.models import PlanningOperationModel, UserModel
    from src.infrastructure.runtime_resources import close_resources

    engine = create_async_engine(database)
    redis = from_url(redis_url, decode_responses=True)
    worker = None
    worker_task = None
    harness = None
    schema_created = False
    original_scan = maintenance.scan_once
    try:
        # This first connection may fail with services stopped; no fallback service is attempted.
        async with engine.begin() as connection:
            await connection.execute(text('CREATE EXTENSION IF NOT EXISTS vector'))
            await connection.run_sync(SQLModel.metadata.create_all)
        schema_created = True
        assert await redis.zcard('arq:queue') == 0, 'dedicated protocol queue must be empty'
        factory = async_sessionmaker(engine, expire_on_commit=False)
        monkeypatch.setattr(db, '_engine', engine)
        monkeypatch.setattr(db, '_session_factory', factory)
        monkeypatch.setattr(settings, 'redis_url', redis_url)
        monkeypatch.setattr(settings, 'knowledge_enabled', False)
        admin = uuid4()
        monkeypatch.setattr(settings, 'knowledge_eval_admin_user_ids', str(admin))
        monkeypatch.setenv('ACCEPTANCE_DIR', str(tmp_path))
        monkeypatch.setenv('ACCEPTANCE_ROLE', 'worker')
        monkeypatch.setattr(readiness, 'STATUS_FILE', tmp_path / 'worker-ready.json')
        monkeypatch.setattr(maintenance, 'scan_once', original_scan)  # restore after isolated patch
        bootstrap.install_isolation()
        # The inherited external_call_guard remains installed. Only this supplier boundary is faked.
        calls = []
        async def supplier(**kwargs):
            calls.append(kwargs['messages'])
            parsed = {'destination': {'city': '东京', 'country': '日本'},
                      'date_range': {'start_date': '2026-10-27', 'end_date': '2026-10-27'},
                      'travelers': ['2名成人'], 'action': 'confirm'}
            plan = {'days': [{'day_number': 1, 'date': '2026-10-27', 'items': [
                {'type': 'attraction', 'name': '浅草寺', 'description': '参观',
                 'start_time': '09:00', 'end_time': '10:00'}]}]}
            return ModelResponse(model='openai/gpt-4o-mini', choices=[{'index': 0,
                'message': {'role': 'assistant', 'content': json.dumps(parsed if len(calls) == 1 else plan)},
                'finish_reason': 'stop'}], usage={'prompt_tokens': 1, 'completion_tokens': 1, 'total_tokens': 2})
        monkeypatch.setattr(client, 'acompletion', supplier)
        from contextlib import asynccontextmanager

        from src.infrastructure.llm.mcp_bridge import amap_bridge
        @asynccontextmanager
        async def no_map():
            yield None
        monkeypatch.setattr(amap_bridge, 'open_session', no_map)
        async with factory() as session, session.begin():
            session.add(UserModel(id=admin, email=f'{admin}@example.invalid', hashed_password='unused'))
        audit = Audit()
        assert await audit.identity() == str(admin)
        manifest = Manifest.create(tmp_path, str(admin))
        manifest.data['token_version'] = audit.version
        manifest.save()
        audit.manifest = manifest
        from src.infrastructure.model_quota import ModelQuota
        monkeypatch.setattr(ModelQuota, 'consume', ModelQuota.consume)  # restore bootstrap wrapper after test
        monkeypatch.setenv('ACCEPTANCE_RUN_ID', manifest.data['run_id'])
        bootstrap.install_task_budget()
        from src.presentation.app import create_app
        app = bootstrap.tag_app(create_app(), manifest.data['run_id'])
        assert not app.dependency_overrides
        harness = Harness(manifest, audit, 'http://127.0.0.1:28080', settings.allowed_origins[0])
        await harness.client.aclose()
        harness.client = httpx.AsyncClient(base_url='http://127.0.0.1:28080/api/v1/',
            transport=httpx.ASGITransport(app=app), trust_env=False, timeout=10)
        assert (await harness.client.get('usage/me', headers={'Cookie': 'access_token=invalid'})).status_code == 401
        token = await audit.token()
        async with factory() as session, session.begin():
            row = await session.get(UserModel, admin)
            assert row is not None
            row.token_version += 1
        assert (await harness.client.get('usage/me', headers={'Cookie': 'access_token=' + token})).status_code == 401
        with pytest.raises(Stop, match='token_version'):
            await audit.token()
        # Test-only fixture reset; production harness NEVER changes this row.
        async with factory() as session, session.begin():
            row = await session.get(UserModel, admin)
            assert row is not None
            row.token_version = 0
            row.is_active = False
        assert (await harness.client.get('usage/me', headers={'Cookie': 'access_token=' + token})).status_code == 401
        async with factory() as session, session.begin():
            row = await session.get(UserModel, admin)
            assert row is not None
            row.is_active = True
        before = await audit.quota()
        harness.budget = Budget(before, datetime.now(UTC).timestamp())
        conversation = await harness.conversation('protocol')
        operation, _response = await harness.turn(conversation, 'initial', '东京一天两人，确认生成')
        row = await audit.operation(operation)
        assert row is not None
        assert row['run_id'] and row['state'] in {'queued', 'dispatch_pending'}
        from src.infrastructure.jobs.worker import WorkerSettings
        worker = create_worker(dict(vars(WorkerSettings)), redis_settings=RedisSettings.from_dsn(redis_url),
                               handle_signals=False, poll_delay=0.02)
        worker_task = asyncio.create_task(worker.async_run())
        row = await harness.wait(operation, timeout=30)
        assert row['state'] == 'succeeded' and row['run_state'] == 'succeeded' and not row['permits']
        versions = await audit.versions(row['trip_id'])
        assert len(versions) == 1 and versions[0]['run_id'] == row['run_id']
        assert versions[0]['operation_id'] == operation == str(UUID(operation))
        after = await audit.quota()
        assert after['user'] - before['user'] == after['global'] - before['global'] == len(calls) == 2
        budget = json.loads((tmp_path / 'call-budget.json').read_text())
        assert budget['used'] == budget['operations'][operation] == len(calls)
        # A foreign exact ID is not adopted or cancelled, even with the same active admin.
        foreign = uuid4()
        async with factory() as session, session.begin():
            session.add(PlanningOperationModel(operation_id=foreign, user_id=admin, kind='turn',
                fingerprint='0' * 64, state='reserved', deadline=datetime.now(UTC).replace(tzinfo=None) + timedelta(minutes=10)))
        assert await harness.cleanup()
        async with factory() as session:
            foreign_row = await session.get(PlanningOperationModel, foreign)
            assert foreign_row is not None and foreign_row.state == 'reserved'
        with pytest.raises(Stop, match='unowned'):
            await audit.operation(str(foreign))
    finally:
        if worker_task:
            worker_task.cancel()
            await asyncio.gather(worker_task, return_exceptions=True)
        if worker:
            await worker.close()
        if harness:
            await harness.client.aclose()
        await close_queue_pool()
        await close_resources()
        await redis.aclose()
        if schema_created:
            # This engine was validated above: only 26544/tripilot_test, never main DB.
            async with engine.begin() as connection:
                await connection.run_sync(SQLModel.metadata.drop_all)
        await engine.dispose()
