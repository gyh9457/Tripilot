"""Finite periodic cleanup; unknown running owners remain occupied."""
import asyncio
import logging
import os

from arq.constants import job_key_prefix, retry_key_prefix
from sqlalchemy import select, update

from src.infrastructure.config import settings
from src.infrastructure.persistence.database import bounded_session
from src.infrastructure.persistence.models import PlanningRunModel
from src.infrastructure.persistence.planning_operations import (
    PROCESS_OWNER,
    get_planning_operations,
)

logger = logging.getLogger(__name__)


async def scan_once():
    operations = get_planning_operations()
    await operations.expire()
    snapshot = await operations.snapshot()
    from src.infrastructure.observability.metrics import record_capacity_snapshot
    record_capacity_snapshot(snapshot)
    logger.info("planning.capacity %s", snapshot)
    # Remove only terminal payloads, never an in-progress worker's Redis lock.
    from src.infrastructure.jobs.queue import _get_pool
    pool = await _get_pool()
    async with bounded_session(operations.factory) as session:
        ids = (await session.execute(select(PlanningRunModel.run_id).where(
            PlanningRunModel.state.in_(("succeeded", "failed", "timed_out", "interrupted", "cancelled")),
            PlanningRunModel.queue_cleaned.is_(False)).limit(100))).scalars().all()
    if ids:
        async with pool.pipeline(transaction=True) as pipe:
            for run_id in ids:
                value = str(run_id)
                pipe.zrem("arq:queue", value)
                pipe.delete(job_key_prefix + value, retry_key_prefix + value)
            await pipe.execute()
        async with operations.transaction() as session:
            await session.execute(update(PlanningRunModel).where(PlanningRunModel.run_id.in_(ids)).values(queue_cleaned=True))


async def scan_loop():
    while True:
        try:
            await scan_once()
        except Exception:  # noqa: BLE001 - A failed scan must retain occupancy and allow the next bounded scan.
            logger.warning("planning.maintenance_unavailable")
        await asyncio.sleep(settings.planning_scan_interval_seconds)


async def start_maintenance():
    logger.info("planning.owner owner_instance=%s pid=%d", PROCESS_OWNER, os.getpid())
    return asyncio.create_task(scan_loop())


async def stop_maintenance(task):
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass
