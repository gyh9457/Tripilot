"""Explicit isolated PostgreSQL fault; never pause an implicit test target."""
import asyncio
import os
import time
from uuid import uuid4
from urllib.parse import urlsplit
from unittest.mock import AsyncMock

import pytest
from httpx import AsyncClient, ASGITransport
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker


@pytest.mark.asyncio
async def test_paused_database_auth_returns_bounded_503_and_recovers(db_engine, monkeypatch, record_testsuite_property):
    container = os.environ.get("PG_PAUSE_CONTAINER_TEST")
    if not container:
        pytest.skip("PG_PAUSE_CONTAINER_TEST must explicitly select the isolated database")
    url = os.environ["DATABASE_URL_TEST"]
    parsed = urlsplit(url)
    assert parsed.hostname == "127.0.0.1" and parsed.port == 55461
    assert container == "tripilot-concurrency-5c4a-pg"
    from src.infrastructure.persistence import database
    from src.infrastructure.config import settings
    from src.infrastructure.persistence.user_repository import SQLModelUserRepository
    from src.infrastructure.auth.jwt import JWTTokenService
    from src.domain.entities.user import User
    from src.presentation.app import create_app
    from src.presentation.dependencies import get_rate_limiter, get_requirement_use_cases
    monkeypatch.setattr(settings, "database_pool_timeout_seconds", 1)
    engine = create_async_engine(url, pool_size=2, max_overflow=0, pool_timeout=1,
                                connect_args={"timeout": 1, "command_timeout": 1,
                                              "connection_class": database.BoundedAsyncpgConnection})
    factory = async_sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(database, "_session_factory", factory)
    async with factory() as session:
        user = await SQLModelUserRepository(session).save(User(email="paused@example.test", hashed_password="unused"))
    app = create_app()
    app.dependency_overrides[get_rate_limiter] = lambda: AsyncMock()
    parser = AsyncMock()
    app.dependency_overrides[get_requirement_use_cases] = lambda: parser
    token = JWTTokenService().create_access_token(user.id, user.token_version)
    from src.infrastructure.model_quota import ModelQuota
    quota = ModelQuota(factory, user_limit=1000, global_limit=5000)
    await quota.consume(user.id)
    task = None
    child = await asyncio.create_subprocess_exec("docker", "pause", container, stdout=asyncio.subprocess.DEVNULL)
    assert await child.wait() == 0
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as http:
            http.cookies.set("access_token", token)
            started = time.monotonic()
            task = asyncio.create_task(http.post("/api/v1/trips/parse", json={"text": "hello"},
                headers={"Origin": "http://localhost:3000", "Idempotency-Key": str(uuid4())}))
            done, _ = await asyncio.wait({task}, timeout=8)
            assert done, "Driver command timeout did not bound authentication/rollback"
            record_testsuite_property("paused_pg_http_seconds", round(time.monotonic() - started, 3))
            response = task.result()
            assert response.status_code == 503
            assert response.json()["error"] == "admission_unavailable"
            parser.parse.assert_not_awaited()
    finally:
        child = await asyncio.create_subprocess_exec("docker", "unpause", container, stdout=asyncio.subprocess.DEVNULL)
        assert await child.wait() == 0
        if task is not None:
            await asyncio.gather(task, return_exceptions=True)
        async with factory() as session:
            assert await SQLModelUserRepository(session).get_by_id(user.id) is not None
        assert (await quota.usage(user.id))["used"] == 1
        assert engine.pool.checkedout() == 0
        await engine.dispose()
