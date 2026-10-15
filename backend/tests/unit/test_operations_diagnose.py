"""Controlled diagnostics exercise real orchestration without live dependencies."""
import asyncio
import importlib
import json
from uuid import UUID

import pytest


def module():
    return importlib.import_module("src.infrastructure.cli.diagnose")


def checks(report):
    return {check["component"]: check for check in report["checks"]}


@pytest.fixture
def probes(monkeypatch):
    diagnose = module()

    async def ok():
        return {}

    for name in ("postgres_probe", "redis_probe", "migrations_probe", "capacity_probe", "worker_probe"):
        monkeypatch.setattr(diagnose, name, ok)
    return diagnose


async def test_postgres_failure_preserves_independent_redis_and_unknown_capacity(probes, monkeypatch):
    async def fail():
        raise RuntimeError("postgresql://user:secret@private-host/customer-body")

    async def forbidden():
        pytest.fail("Postgres-dependent reads must be skipped")

    monkeypatch.setattr(probes, "postgres_probe", fail)
    monkeypatch.setattr(probes, "migrations_probe", forbidden)
    monkeypatch.setattr(probes, "capacity_probe", forbidden)
    report = await probes.diagnose()
    result = checks(report)
    assert report["status"] == "failed"
    assert result["postgres"]["status"] == "failed"
    assert result["redis"]["status"] == "ok"
    for component in ("migrations", "capacity"):
        assert result[component]["status"] == "unknown"
        assert result[component].get("details") is None
    assert "secret" not in json.dumps(report)
    assert "private-host" not in json.dumps(report)


async def test_redis_failure_does_not_prevent_database_reads(probes, monkeypatch):
    async def fail():
        raise OSError("redis://secret@private-host")

    async def capacity():
        return {"active": 2, "reserved": 1, "queued": 1, "running": 0,
                "suspect": 0, "model": 0, "mcp": 0}

    monkeypatch.setattr(probes, "redis_probe", fail)
    monkeypatch.setattr(probes, "capacity_probe", capacity)
    report = await probes.diagnose()
    result = checks(report)
    assert report["status"] == "failed"
    assert result["postgres"]["status"] == "ok"
    assert result["migrations"]["status"] == "ok"
    assert result["capacity"]["details"]["active"] == 2


async def test_hung_probe_times_out_while_other_probe_finishes(probes, monkeypatch):
    finished = asyncio.Event()

    async def hang():
        try:
            await asyncio.Event().wait()
        finally:
            finished.set()

    monkeypatch.setattr(probes, "DEPENDENCY_TIMEOUT_SECONDS", 0.02)
    monkeypatch.setattr(probes, "redis_probe", hang)
    report = await asyncio.wait_for(probes.diagnose(), timeout=0.5)
    assert finished.is_set()
    assert checks(report)["redis"]["reason"] == "timeout"
    assert checks(report)["postgres"]["status"] == "ok"
    assert report["status"] == "failed"


async def test_default_never_claims_worker_consumer_or_external_verification(probes, monkeypatch):
    async def forbidden():
        pytest.fail("Local worker probe requires --worker-instance")

    monkeypatch.setattr(probes, "worker_probe", forbidden)
    report = await probes.diagnose()
    result = checks(report)
    assert report["status"] == "ok"
    assert result["worker"]["status"] == "not_checked"
    assert result["consumer"]["status"] == "not_verified"
    assert result["model"]["status"] == "not_checked"
    assert result["mcp"]["status"] == "not_checked"


async def test_worker_instance_ready_is_not_consumer_verification(probes):
    report = await probes.diagnose(worker_instance=True)
    assert checks(report)["worker"]["reason"] == "instance_ready"
    assert checks(report)["consumer"]["status"] == "not_verified"


async def test_fresh_worker_heartbeat_cannot_mask_failed_dependency(probes, monkeypatch):
    async def fail():
        raise OSError('synthetic-dependency-failure')

    monkeypatch.setattr(probes, 'postgres_probe', fail)
    report = await probes.diagnose(worker_instance=True)
    assert checks(report)['worker']['status'] == 'failed'
    assert checks(report)['worker']['reason'] == 'dependency_unavailable'


async def test_operation_failure_is_redacted_without_affecting_other_results(probes, monkeypatch):
    async def fail(operation_id):
        raise ValueError("user-body fingerprint secret")

    monkeypatch.setattr(probes, "operation_probe", fail)
    report = await probes.diagnose(UUID("00000000-0000-0000-0000-000000000001"))
    assert checks(report)["operation"]["status"] == "failed"
    assert checks(report)["capacity"]["status"] == "ok"
    assert "fingerprint" not in json.dumps(report)
    assert "user-body" not in json.dumps(report)


def test_cli_exits_nonzero_and_emits_structured_safe_failure(probes, monkeypatch, capsys):
    async def fail():
        raise RuntimeError("password-secret")

    monkeypatch.setattr(probes, "postgres_probe", fail)
    assert probes.main([]) == 1
    output = capsys.readouterr()
    assert output.err == ""
    report = json.loads(output.out)
    assert report["status"] == "failed"
    assert "password-secret" not in output.out
    for check in report["checks"]:
        assert {"component", "status", "reason", "elapsed_seconds"} <= check.keys()


class DatabaseResult:
    def __init__(self, *, rows=(), row=None):
        self.rows = rows
        self.row = row

    def all(self):
        return self.rows

    def mappings(self):
        return self

    def first(self):
        return self.row


@pytest.fixture
def database_boundary(monkeypatch):
    from contextlib import asynccontextmanager

    diagnose = module()
    statements = []
    responses = []

    class Connection:
        async def execute(self, statement, parameters=None):
            statements.append((str(statement), parameters))
            return responses.pop(0) if responses else DatabaseResult()

    @asynccontextmanager
    async def connection(*args, **kwargs):
        yield Connection()

    monkeypatch.setattr(diagnose, "_connection", connection)
    return diagnose, statements, responses


async def test_capacity_snapshot_counts_only_allowlisted_states_and_permits(database_boundary):
    diagnose, statements, responses = database_boundary
    responses.extend([
        DatabaseResult(rows=[("reserved", 2), ("dispatch_pending", 1), ("queued", 3),
                             ("running", 1), ("suspect", 1), ("succeeded", 99)]),
        DatabaseResult(rows=[("model", 2), ("mcp", 1), ("unexpected-secret", 42)]),
    ])
    assert await diagnose.capacity_probe() == {
        "active": 8, "reserved": 2, "queued": 4, "running": 1,
        "suspect": 1, "model": 2, "mcp": 1,
    }
    assert all(query.strip().upper().startswith("SELECT ") for query, _ in statements)


async def test_operation_snapshot_selects_only_safe_fields(database_boundary):
    diagnose, statements, responses = database_boundary
    operation_id = UUID("00000000-0000-0000-0000-000000000001")
    responses.append(DatabaseResult(row={
        "operation_id": operation_id, "run_id": None, "state": "reserved",
        "owner_instance": "owner-test", "deadline": None,
        "run_state": None, "run_owner_instance": None, "run_deadline": None,
    }))
    result = await diagnose.operation_probe(operation_id)
    assert result == {"operation_id": str(operation_id), "run_id": None,
                      "state": "reserved", "owner_instance": "owner-test", "deadline": None,
                      "run_state": None, "run_owner_instance": None, "run_deadline": None}
    query, parameters = statements[0]
    assert parameters == {"operation_id": operation_id}
    assert "*" not in query
    for forbidden in ("response", "fingerprint", "user_id", "error", "context"):
        assert forbidden not in query


async def test_postgres_probe_uses_select_one(database_boundary):
    diagnose, statements, _ = database_boundary
    assert await diagnose.postgres_probe() == {}
    assert statements == [("SELECT 1", None)]


async def test_redis_ping_closes_client_even_when_ping_fails(monkeypatch):
    diagnose = module()
    closed = []

    class Redis:
        async def ping(self):
            raise OSError("secret")

        async def aclose(self):
            closed.append(True)

    monkeypatch.setattr(diagnose, "_redis", lambda: Redis())
    with pytest.raises(OSError):
        await diagnose.redis_probe()
    assert closed == [True]


async def test_migration_mismatch_retains_safe_heads_and_fails(monkeypatch):
    diagnose = module()
    original = diagnose.migrations_probe

    async def live_heads():
        return {"old_revision"}

    monkeypatch.setattr(diagnose, "_live_heads", live_heads)
    monkeypatch.setattr(diagnose, "_packaged_heads", lambda: {"new_revision"})
    result = await diagnose._probe("migrations", original, 1, "heads_match")
    assert result["status"] == "failed"
    assert result["reason"] == "heads_mismatch"
    assert result["details"] == {"packaged_heads": ["new_revision"], "live_heads": ["old_revision"]}


def test_import_does_not_load_application_settings_or_dotenv(tmp_path):
    import os
    import subprocess
    import sys
    from pathlib import Path

    (tmp_path / ".env").write_text("APP_ENV=broken-synthetic-setting\n")
    backend = Path(__file__).resolve().parents[2]
    completed = subprocess.run(
        [sys.executable, "-c", ("import sys; import src.infrastructure.cli.diagnose; "
         "assert 'src.infrastructure.config' not in sys.modules")],
        cwd=tmp_path, env={**os.environ, "PYTHONPATH": str(backend)},
        capture_output=True, text=True, timeout=10, check=False,
    )
    assert completed.returncode == 0, completed.stderr


async def test_global_deadline_keeps_completed_independent_results(probes, monkeypatch):
    async def hang():
        await asyncio.Event().wait()

    monkeypatch.setattr(probes, "TOTAL_TIMEOUT_SECONDS", 0.03)
    monkeypatch.setattr(probes, "migrations_probe", hang)
    report = await asyncio.wait_for(probes.diagnose(), 0.5)
    assert report["status"] == "failed"
    result = checks(report)
    assert result["postgres"]["status"] == "ok"
    assert result["redis"]["status"] == "ok"
    assert result["capacity"]["status"] == "ok"
    assert result["migrations"]["status"] == "failed"
    assert result["diagnosis"]["reason"] == "total_timeout"


def test_invalid_cli_input_is_structured_and_does_not_echo_sensitive_input(probes, capsys):
    assert probes.main(["--operation", "secret-user-body"]) == 1
    output = capsys.readouterr()
    assert output.err == ""
    assert "secret-user-body" not in output.out
    assert checks(json.loads(output.out))["diagnosis"]["reason"] == "invalid_arguments"


async def test_connection_reads_environment_at_call_and_disposes_after_failure(monkeypatch):
    diagnose = module()
    observed = {}

    class Connection:
        async def close(self):
            observed["closed"] = True

    class Engine:
        async def connect(self):
            return Connection()

        async def dispose(self):
            observed["disposed"] = True

    def engine(url, **kwargs):
        observed["url"] = url
        observed["read_only"] = kwargs["connect_args"]["server_settings"]["default_transaction_read_only"]
        return Engine()

    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://synthetic@127.0.0.1:9/diagnose_test")
    monkeypatch.setattr(diagnose, "create_async_engine", engine)
    with pytest.raises(RuntimeError):
        async with diagnose._connection():
            raise RuntimeError("synthetic failure")
    assert observed == {"url": "postgresql+asyncpg://synthetic@127.0.0.1:9/diagnose_test",
                        "read_only": "on", "closed": True, "disposed": True}


async def test_connection_disposes_engine_when_connection_close_is_cancelled(monkeypatch):
    diagnose = module()
    disposed = []

    class Connection:
        async def close(self):
            raise asyncio.CancelledError

    class Engine:
        async def connect(self):
            return Connection()

        async def dispose(self):
            disposed.append(True)

    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://synthetic@127.0.0.1:9/diagnose_test")
    monkeypatch.setattr(diagnose, "create_async_engine", lambda *args, **kwargs: Engine())
    with pytest.raises(asyncio.CancelledError):
        async with diagnose._connection():
            pass
    assert disposed == [True]


async def test_failed_connection_close_invalidates_before_dispose(monkeypatch):
    diagnose = module()
    observed = []

    class Connection:
        async def close(self):
            raise TimeoutError('private-driver-error')

        async def invalidate(self):
            observed.append('invalidate')

    class Engine:
        async def connect(self):
            return Connection()

        async def dispose(self):
            observed.append('dispose')

    monkeypatch.setenv('DATABASE_URL', 'postgresql+asyncpg://synthetic@127.0.0.1:9/diagnose_test')
    monkeypatch.setattr(diagnose, 'create_async_engine', lambda *args, **kwargs: Engine())
    async with diagnose._connection():
        pass
    assert observed == ['invalidate', 'dispose']


@pytest.mark.parametrize("process_start,heartbeat,ready", [
    ("original", True, True), ("reused-pid", True, False), ("original", False, False),
])
async def test_worker_readiness_requires_matching_process_and_heartbeat(
    monkeypatch, tmp_path, process_start, heartbeat, ready,
):
    diagnose = module()
    instance = "00000000-0000-0000-0000-000000000002"
    status = tmp_path / "worker.json"
    status.write_text(json.dumps({"instance": instance, "pid": 42, "process_start": "original"}))
    monkeypatch.setattr(diagnose, "WORKER_STATUS_FILE", status)
    monkeypatch.setattr(diagnose, "_process_start", lambda pid: process_start)
    closed = []

    class Redis:
        async def get(self, key):
            assert key == "tripilot:worker:ready:" + instance
            return instance.encode() if heartbeat else None

        async def aclose(self):
            closed.append(True)

    monkeypatch.setattr(diagnose, "_redis", lambda: Redis())
    result = await diagnose._probe("worker", diagnose.worker_probe, 1, "instance_ready")
    assert result["status"] == ("ok" if ready else "failed")
    if process_start == "original":
        assert closed == [True]
