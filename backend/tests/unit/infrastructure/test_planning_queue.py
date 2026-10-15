import pytest
from unittest.mock import AsyncMock
from uuid import uuid4


@pytest.mark.asyncio
async def test_explicit_run_is_the_arq_identity_with_bounded_expiry(monkeypatch):
    from src.infrastructure.jobs import queue
    pool = AsyncMock()
    monkeypatch.setattr(queue, "_get_pool", AsyncMock(return_value=pool))
    run, trip, user = uuid4(), uuid4(), uuid4()
    await queue.ArqJobQueue().enqueue_trip_generation(trip, user, run_id=run)
    assert pool.enqueue_job.await_args.kwargs["_job_id"] == str(run)
    assert pool.enqueue_job.await_args.kwargs["_expires"] == queue.settings.planning_queue_timeout_seconds
