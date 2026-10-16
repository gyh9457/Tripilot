"""Observe durable stop intent while preserving the business task's cleanup chain."""
import asyncio
import logging
from contextlib import asynccontextmanager

logger = logging.getLogger(__name__)


@asynccontextmanager
async def managed_operation(operations, operation, *, interval=.5):
    task = asyncio.current_task()
    assert task is not None

    async def watch():
        while True:
            try:
                if await operations.cancellation_requested(operation.operation_id):
                    task.cancel()
                    return
            except Exception:  # noqa: BLE001 - Storage failures never imply cancellation confirmation.
                logger.warning("planning.cancel_poll_unavailable operation_id=%s", operation.operation_id)
            await asyncio.sleep(interval)

    watcher = asyncio.create_task(watch())
    try:
        yield
    finally:
        watcher.cancel()
        try:
            await watcher
        except asyncio.CancelledError:
            pass
