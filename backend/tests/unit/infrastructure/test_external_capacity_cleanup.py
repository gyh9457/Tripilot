import asyncio
from uuid import uuid4
from unittest.mock import AsyncMock
import pytest


@pytest.mark.asyncio
async def test_repeated_task_cancellation_does_not_interrupt_permit_release(monkeypatch):
    from src.infrastructure import external_capacity
    entered, release_started, allow_release = asyncio.Event(), asyncio.Event(), asyncio.Event()
    permits = {uuid4()}
    token = next(iter(permits))
    operations = AsyncMock()
    operations.acquire_permit.return_value = token
    async def release(value):
        release_started.set()
        await allow_release.wait()
        permits.remove(value)
    operations.release_permit.side_effect = release
    monkeypatch.setattr(external_capacity, "get_planning_operations", lambda: operations)
    async def work():
        async with external_capacity.external_permit("mcp"):
            entered.set()
            await asyncio.Event().wait()
    task = asyncio.create_task(work())
    await entered.wait()
    task.cancel()
    await release_started.wait()
    task.cancel()  # ARQ and the application deadline can cancel the same task twice.
    allow_release.set()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert not permits
