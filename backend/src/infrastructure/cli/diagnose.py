"""Read-only diagnostics for a trusted operations container."""
import argparse
import asyncio
import json
import os
from contextlib import asynccontextmanager
from pathlib import Path
from time import monotonic
from uuid import UUID

import asyncpg
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from redis.asyncio import from_url
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

DEPENDENCY_TIMEOUT_SECONDS = 3
MIGRATION_TIMEOUT_SECONDS = 10
TOTAL_TIMEOUT_SECONDS = 25
WORKER_STATUS_FILE = Path("/tmp/tripilot-worker-ready.json")


class ProbeFailure(Exception):
    """Only fixed reason codes and explicitly safe details cross this boundary."""

    def __init__(self, reason, details=None):
        self.reason = reason
        self.details = details


class BoundedConnection(asyncpg.Connection):
    async def close(self, *, timeout=None):
        # asyncpg can otherwise await cancellation acknowledgment before its own timeout.
        async with asyncio.timeout(1):
            await super().close(timeout=1)


async def _close(awaitable):
    try:
        async with asyncio.timeout(1):
            await awaitable
        return True
    except Exception:  # noqa: BLE001 - closing cannot expose a driver exception
        return False


@asynccontextmanager
async def _connection():
    # Local, unshared connections keep this CLI independent of .env/application startup.
    engine = create_async_engine(
        os.environ["DATABASE_URL"], poolclass=NullPool,
        connect_args={"timeout": 1, "command_timeout": 2, "connection_class": BoundedConnection,
                      "server_settings": {"default_transaction_read_only": "on",
                                          "statement_timeout": "2500"}},
    )
    connection = None
    try:
        connection = await engine.connect()
        yield connection
    finally:
        try:
            if connection is not None and not await _close(connection.close()):
                await _close(connection.invalidate())
        finally:
            await _close(engine.dispose())


def _redis():
    return from_url(os.environ["REDIS_URL"], max_connections=1,
                    socket_connect_timeout=1, socket_timeout=1,
                    retry_on_timeout=False)


def _packaged_heads():
    root = Path(__file__).resolve().parents[3]
    config = Config(str(root / "alembic.ini"))
    config.set_main_option("script_location", str(root / "migrations"))
    return set(ScriptDirectory.from_config(config).get_heads())


async def _live_heads():
    async with _connection() as connection:
        return set(await connection.run_sync(
            lambda conn: MigrationContext.configure(conn).get_current_heads()
        ))


def _check(component, status, reason, elapsed_seconds=0, details=None):
    result = {"component": component, "status": status, "reason": reason,
              "elapsed_seconds": round(elapsed_seconds, 3)}
    if details is not None:
        result["details"] = details
    return result


async def _probe(component, action, timeout, reason="reachable"):
    started = monotonic()
    try:
        async with asyncio.timeout(timeout):
            details = await action()
        return _check(component, "ok", reason, monotonic() - started, details)
    except TimeoutError:
        return _check(component, "failed", "timeout", monotonic() - started)
    except ProbeFailure as exc:
        return _check(component, "failed", exc.reason, monotonic() - started, exc.details)
    except Exception:  # noqa: BLE001 - driver errors may contain credentials or SQL
        return _check(component, "failed", "probe_failed", monotonic() - started)


async def postgres_probe():
    async with _connection() as connection:
        await connection.execute(text("SELECT 1"))
    return {}


async def redis_probe():
    redis = _redis()
    try:
        await redis.ping()
        return {}
    finally:
        await _close(redis.aclose())


async def migrations_probe():
    expected = _packaged_heads()
    actual = await _live_heads()
    details = {"packaged_heads": sorted(expected), "live_heads": sorted(actual)}
    if expected != actual:
        raise ProbeFailure("heads_mismatch", details)
    return details


async def capacity_probe():
    async with _connection() as connection:
        states = dict((await connection.execute(text(
            "SELECT state, count(*) FROM planning_operations GROUP BY state"
        ))).all())
        permits = dict((await connection.execute(text(
            "SELECT kind, count(*) FROM planning_external_permits GROUP BY kind"
        ))).all())
    return {"active": sum(states.get(state, 0) for state in
                           ("reserved", "dispatch_pending", "queued", "running", "suspect")),
            "reserved": states.get("reserved", 0),
            "queued": states.get("dispatch_pending", 0) + states.get("queued", 0),
            "running": states.get("running", 0), "suspect": states.get("suspect", 0),
            "model": permits.get("model", 0), "mcp": permits.get("mcp", 0)}


async def operation_probe(operation_id):
    async with _connection() as connection:
        row = (await connection.execute(text(
            "SELECT o.operation_id, o.run_id, o.state, o.owner_instance, o.deadline, "
            "r.state AS run_state, r.owner_instance AS run_owner_instance, "
            "r.deadline AS run_deadline FROM planning_operations o "
            "LEFT JOIN planning_runs r ON r.run_id = o.run_id "
            "WHERE o.operation_id = :operation_id"
        ), {"operation_id": operation_id})).mappings().first()
    if row is None:
        raise ProbeFailure("operation_not_found")
    return {key: str(value) if value is not None else None for key, value in row.items()}


def _process_start(pid):
    return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[19]


async def worker_probe():
    status = json.loads(WORKER_STATUS_FILE.read_text())
    pid = status["pid"]
    if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
        raise ProbeFailure("instance_not_ready")
    # This command runs inside the Worker container; /proc identifies this exact process.
    if _process_start(pid) != status.get("process_start"):
        raise ProbeFailure("instance_not_ready")
    instance = str(UUID(status["instance"]))
    redis = _redis()
    try:
        if await redis.get("tripilot:worker:ready:" + instance) != instance.encode():
            raise ProbeFailure("instance_not_ready")
        return {}
    finally:
        await _close(redis.aclose())


async def diagnose(operation_id: UUID | None = None, *, worker_instance: bool = False):
    results = []
    pending = {}

    def start(component, action, timeout=DEPENDENCY_TIMEOUT_SECONDS, reason="reachable"):
        pending[component] = asyncio.create_task(_probe(component, action, timeout, reason))

    try:
        async with asyncio.timeout(TOTAL_TIMEOUT_SECONDS):
            start("postgres", postgres_probe)
            start("redis", redis_probe)
            if worker_instance:
                start("worker", worker_probe, reason="instance_ready")
            postgres = await pending["postgres"]
            if postgres["status"] == "ok":
                start("migrations", migrations_probe, MIGRATION_TIMEOUT_SECONDS, "heads_match")
                start("capacity", capacity_probe, reason="snapshot")
                if operation_id is not None:
                    start("operation", lambda: operation_probe(operation_id), reason="snapshot")
            else:
                for component in ("migrations", "capacity", *(("operation",) if operation_id else ())):
                    results.append(_check(component, "unknown", "postgres_unavailable"))
            await asyncio.gather(*pending.values())
    except TimeoutError:
        results.append(_check("diagnosis", "failed", "total_timeout", TOTAL_TIMEOUT_SECONDS))
    finally:
        for task in pending.values():
            if not task.done():
                task.cancel()
        await asyncio.gather(*pending.values(), return_exceptions=True)
        for component, task in pending.items():
            if not task.cancelled() and task.exception() is None:
                results.append(task.result())
            else:
                results.append(_check(component, "failed", "total_timeout"))
    if not worker_instance:
        results.append(_check("worker", "not_checked", "not_requested"))
    elif any(item['component'] in ('postgres', 'redis') and item['status'] != 'ok' for item in results):
        for item in results:
            if item['component'] == 'worker' and item['status'] == 'ok':
                item.update(status='failed', reason='dependency_unavailable')
    results.extend([
        _check("consumer", "not_verified", "no_task_observed"),
        _check("model", "not_checked", "not_requested"),
        _check("mcp", "not_checked", "not_requested"),
    ])
    return {"status": "failed" if any(item["status"] == "failed" for item in results) else "ok",
            "checks": results}


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ProbeFailure("invalid_arguments")


def main(argv=None) -> int:
    parser = _Parser(description="Read-only trusted container diagnostics")
    parser.add_argument("--operation", type=UUID)
    parser.add_argument("--worker-instance", action="store_true",
                        help="Check local readiness inside the Worker container")
    try:
        args = parser.parse_args(argv)
        report = asyncio.run(diagnose(args.operation, worker_instance=args.worker_instance))
    except ProbeFailure as exc:
        report = {"status": "failed", "checks": [_check("diagnosis", "failed", exc.reason)]}
    except Exception:  # noqa: BLE001 - keep configuration and driver errors out of output
        report = {"status": "failed", "checks": [_check("diagnosis", "failed", "probe_failed")]}
    print(json.dumps(report))
    return 0 if report["status"] == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
