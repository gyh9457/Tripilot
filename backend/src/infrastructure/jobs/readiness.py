"""Current Worker instance heartbeat and container healthcheck entry point."""
import asyncio
import json
import os
from pathlib import Path
from uuid import uuid4

from redis.asyncio import from_url

from src.infrastructure.config import settings
from src.infrastructure.readiness import check_dependencies

STATUS_FILE = Path("/tmp/tripilot-worker-ready.json")
HEARTBEAT_SECONDS = 10
HEARTBEAT_TTL_SECONDS = 30
KEY_PREFIX = "tripilot:worker:ready:"


def process_start(pid: int) -> str | None:
    # Linux PID reuse (including container PID 1 after restart) must not revive an old file.
    path = Path(f"/proc/{pid}/stat")
    if path.exists():
        return path.read_text().rsplit(")", 1)[1].split()[19]
    os.kill(pid, 0)
    return None


async def heartbeat(ctx) -> None:
    key = KEY_PREFIX + ctx["readiness_instance"]
    while True:
        try:
            await check_dependencies()
            async with asyncio.timeout(3):
                await ctx["redis"].set(key, ctx["readiness_instance"], ex=HEARTBEAT_TTL_SECONDS)
        except Exception:  # noqa: BLE001 - suppress credential-bearing driver errors
            # Dependency failure must invalidate an otherwise fresh heartbeat.
            try:
                async with asyncio.timeout(1):
                    await ctx["redis"].delete(key)
            except Exception:  # noqa: BLE001, S110 - key expires if Redis is unavailable
                pass
        await asyncio.sleep(HEARTBEAT_SECONDS)


async def start_readiness(ctx) -> None:
    instance = str(uuid4())
    ctx["readiness_instance"] = instance
    temporary = STATUS_FILE.with_suffix(".tmp")
    temporary.write_text(json.dumps({
        "instance": instance, "pid": os.getpid(), "process_start": process_start(os.getpid()),
    }))
    temporary.replace(STATUS_FILE)
    ctx["readiness_task"] = asyncio.create_task(heartbeat(ctx))


async def stop_readiness(ctx) -> None:
    task = ctx.get("readiness_task")
    if task is not None:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
    STATUS_FILE.unlink(missing_ok=True)
    try:
        async with asyncio.timeout(1):
            await ctx["redis"].delete(KEY_PREFIX + ctx["readiness_instance"])
    except Exception:  # noqa: BLE001, S110 - key expires if Redis is unavailable
        pass


async def worker_ready() -> bool:
    try:
        async with asyncio.timeout(4):
            status = json.loads(STATUS_FILE.read_text())
            if process_start(status["pid"]) != status.get("process_start"):
                return False
            await check_dependencies()
            redis = from_url(settings.redis_url, socket_connect_timeout=1, socket_timeout=1)
            try:
                value = await redis.get(KEY_PREFIX + status["instance"])
                return value == status["instance"].encode()
            finally:
                await redis.aclose()
    except Exception:  # noqa: BLE001 - suppress credential-bearing driver errors
        return False


def main() -> None:
    raise SystemExit(0 if asyncio.run(worker_ready()) else 1)


if __name__ == "__main__":
    main()
