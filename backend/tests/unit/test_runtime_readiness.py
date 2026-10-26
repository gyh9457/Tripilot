import asyncio
import json
import os
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from src.presentation.routes import health


@pytest.mark.parametrize("failure", [False, True])
async def test_readiness_reports_dependency_failure_without_details(monkeypatch, failure):
    async def check():
        if failure:
            raise RuntimeError("postgresql://user:secret@private-host")

    monkeypatch.setattr(health, "check_dependencies", check, raising=False)
    app = FastAPI()
    app.include_router(health.router, prefix="/api/v1")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        alive = await client.get("/api/v1/health")
        ready = await client.get("/api/v1/health/ready")
    assert alive.json() == {"status": "ok"}
    assert ready.status_code == (503 if failure else 200)
    assert ready.json() == {"status": "unavailable" if failure else "ready"}


async def test_dependency_probe_runs_actual_sql_and_ping_and_closes(monkeypatch):
    from src.infrastructure import readiness

    sql = []
    connection = AsyncMock()
    connection.execute.side_effect = lambda query: sql.append(str(query))

    @asynccontextmanager
    async def connect():
        yield connection

    engine = SimpleNamespace(connect=connect)
    redis = AsyncMock()
    monkeypatch.setattr(readiness, "get_engine", lambda: engine)
    monkeypatch.setattr(readiness, "from_url", lambda *a, **kw: redis)
    await readiness.check_dependencies()
    assert sql == ["SELECT 1"]
    assert redis.ping.await_count == 1
    assert redis.aclose.await_count == 1


async def test_dependency_probe_is_bounded(monkeypatch):
    from src.infrastructure import readiness

    @asynccontextmanager
    async def connect():
        await asyncio.sleep(10)
        yield None

    engine = SimpleNamespace(connect=connect)
    monkeypatch.setattr(readiness, "get_engine", lambda: engine)
    monkeypatch.setattr(readiness, "DEPENDENCY_TIMEOUT_SECONDS", 0.01)
    with pytest.raises(TimeoutError):
        await asyncio.wait_for(readiness.check_dependencies(), 0.2)


async def test_worker_probe_rejects_old_instance_key(monkeypatch, tmp_path):
    from src.infrastructure.jobs import readiness

    path = tmp_path / "worker.json"
    path.write_text(json.dumps({"instance": "new", "pid": os.getpid(), "process_start": readiness.process_start(os.getpid())}))
    redis = AsyncMock()
    redis.get.side_effect = lambda key: b"old" if key.endswith("old") else None
    monkeypatch.setattr(readiness, "STATUS_FILE", path)
    monkeypatch.setattr(readiness, "from_url", lambda *a, **kw: redis)
    monkeypatch.setattr(readiness, "check_dependencies", AsyncMock())
    assert not await readiness.worker_ready()
    redis.get.side_effect = lambda key: b"new" if key.endswith("new") else None
    assert await readiness.worker_ready()


async def test_worker_startup_creates_new_identity_and_shutdown_clears_it(monkeypatch, tmp_path):
    from src.infrastructure.jobs import readiness

    monkeypatch.setattr(readiness, "STATUS_FILE", tmp_path / "worker.json")
    monkeypatch.setattr(readiness, "check_dependencies", AsyncMock())
    redis = AsyncMock()
    ctx = {"redis": redis}
    await readiness.start_readiness(ctx)
    first = json.loads(readiness.STATUS_FILE.read_text())
    await asyncio.sleep(0)
    assert first["pid"] == os.getpid()
    assert redis.set.await_count == 1
    assert redis.set.call_args.kwargs == {"ex": 30}
    await readiness.stop_readiness(ctx)
    assert not readiness.STATUS_FILE.exists()
    await readiness.start_readiness(ctx)
    assert json.loads(readiness.STATUS_FILE.read_text())["instance"] != first["instance"]
    await readiness.stop_readiness(ctx)


@pytest.mark.parametrize("missing", ["database_url", "redis_url"])
def test_production_requires_explicit_dependency_urls(missing, monkeypatch):
    from pydantic import ValidationError

    from src.infrastructure.config import Settings

    values = {
        "app_env": "production", "cookie_secure": True, "jwt_secret": "s" * 32,
        "registration_enabled": False, "cors_origins": "https://frontend.test",
        "frontend_url": "https://frontend.test", "llm_base_url": "https://model.test/v1",
        "database_url": "postgresql+asyncpg://user:synthetic@db/tripilot",
        "redis_url": "redis://redis:6379/0",
    }
    del values[missing]
    monkeypatch.delenv(missing.upper(), raising=False)
    with pytest.raises(ValidationError, match=missing.upper()):
        Settings(_env_file=None, **values)


def test_worker_shutdown_waits_for_running_jobs_with_bounded_timeout(monkeypatch):
    import signal

    from arq.worker import Worker, create_worker

    from src.infrastructure.jobs.worker import WorkerSettings

    handlers = {}
    monkeypatch.setattr(Worker, "_add_signal_handler", lambda self, sig, fn: handlers.update({sig: fn}))
    worker = create_worker(cast(Any, WorkerSettings))
    assert worker.job_timeout_s == WorkerSettings.job_timeout
    assert worker._job_completion_wait == WorkerSettings.job_completion_wait
    assert handlers[signal.SIGTERM] == worker.handle_sig_wait_for_completion
