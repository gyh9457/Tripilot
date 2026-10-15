"""Test-only entrypoints for the isolated two-API concurrency run."""

import argparse
import asyncio
import os
from pathlib import Path


def install_enqueue_ack_fault():
    """Test-only fault after real Redis enqueue AND real Worker DB claim."""
    from src.infrastructure.jobs.queue import ArqJobQueue
    from src.infrastructure.persistence.planning_operations import get_planning_operations

    marker = Path(os.environ["CONCURRENCY_RESULTS_DIR"]) / "drop-enqueue-ack"
    original = ArqJobQueue.enqueue_trip_generation

    async def enqueue(self, trip_id, user_id, context=None, *, run_id=None):
        lose_ack = marker.exists()
        if lose_ack:
            marker.unlink()
        await original(self, trip_id, user_id, context, run_id=run_id)
        if lose_ack:
            async with asyncio.timeout(5):
                while True:
                    operation = await get_planning_operations().run_operation(run_id)
                    if operation is not None and operation.state == "running":
                        marker.with_suffix(".observed").write_text(str(run_id))
                        raise TimeoutError(
                            "Injected lost enqueue acknowledgement after durable claim"
                        )
                    await asyncio.sleep(0.02)

    ArqJobQueue.enqueue_trip_generation = enqueue


def prepare():
    from tests.browser_support.bootstrap import refuse_private_env_files, validate_environment
    from tests.browser_support.guard import install_from_env

    refuse_private_env_files()
    names = ("FAKE", "API", "API2", "FRONTEND", "PG", "REDIS")
    ports = {name: int(os.environ[f"E2E_{name}_PORT"]) for name in names}
    if len(set(ports.values())) != 6 or any(not 1024 <= p <= 65535 for p in ports.values()):
        raise ValueError("Concurrency resources must use six distinct unprivileged ports")
    allowed = os.environ["E2E_ALLOWED_PORTS"]
    if {int(p) for p in allowed.split(",")} != set(ports.values()):
        raise ValueError("Unexpected concurrency allowed port")
    # Reuse the existing exact resource/secret validation, then add the second
    # allocated API listener to the socket guard. No user-selected targets.
    try:
        os.environ["E2E_ALLOWED_PORTS"] = ",".join(
            str(p) for name, p in ports.items() if name != "API2"
        )
        validate_environment()
    finally:
        os.environ["E2E_ALLOWED_PORTS"] = allowed
    install_from_env()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("service", choices=("api", "worker", "seed"))
    service = parser.parse_args().service
    prepare()
    if service == "seed":
        from tests.browser_support.data import seed

        asyncio.run(seed())
        return
    from src.infrastructure.llm import mcp_bridge

    mcp_bridge._AMAP_MCP_URL = f"http://127.0.0.1:{os.environ['E2E_FAKE_PORT']}/mcp?key={{key}}"
    if service == "api":
        import uvicorn

        from src.main import app

        install_enqueue_ack_fault()

        uvicorn.run(app, host="127.0.0.1", port=int(os.environ["E2E_API_PORT"]), loop="asyncio")
    else:
        import logging

        from arq.worker import run_worker

        from src.infrastructure.jobs.worker import WorkerSettings

        logging.basicConfig(level=logging.INFO)
        run_worker(dict(vars(WorkerSettings)))


if __name__ == "__main__":
    main()
