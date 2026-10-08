import json
from typing import cast
from uuid import UUID, uuid4

import fakeredis.aioredis
import pytest
from opentelemetry.sdk.trace import TracerProvider
from redis.asyncio import Redis

from src.domain.entities.trip import TripStatus
from src.domain.value_objects.generation_progress import GenerationStage
from src.infrastructure.jobs.publisher import RedisStatusPublisher
from src.infrastructure.jobs.progress import RedisGenerationProgress
from src.infrastructure.jobs.queue import ArqJobQueue


class FakePool:
    def __init__(self):
        self.jobs = []

    async def enqueue_job(self, function, *args):
        self.jobs.append((function, args))


class FakeRedis:
    def __init__(self):
        self.published = []

    async def publish(self, channel, message):
        self.published.append((channel, message))


async def test_job_queue_reports_queued_only_after_enqueue_returns(monkeypatch):
    import src.infrastructure.jobs.queue as queue_module

    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    progress = RedisGenerationProgress(redis)
    trip_id, user_id = uuid4(), uuid4()

    class Pool:
        async def enqueue_job(self, function, *args):
            assert await progress.snapshot(trip_id) is None
            assert function == "generate_itinerary"
            assert args[0:2] == (str(trip_id), str(user_id))
            assert UUID(args[-1]).version == 7
            return object()

    async def get_pool():
        return Pool()

    monkeypatch.setattr(queue_module, "_get_pool", get_pool)
    await ArqJobQueue(progress).enqueue_trip_generation(trip_id, user_id)
    snapshot = await progress.snapshot(trip_id)
    assert snapshot is not None
    assert snapshot.stage == GenerationStage.QUEUED


async def test_worker_start_wins_over_late_queued(monkeypatch):
    import src.infrastructure.jobs.queue as queue_module

    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    progress = RedisGenerationProgress(redis)
    trip_id, user_id = uuid4(), uuid4()

    class Pool:
        async def enqueue_job(self, function, *args):
            await progress.publish(trip_id, UUID(args[-1]), GenerationStage.STARTED, 1)
            return object()

    async def get_pool():
        return Pool()

    monkeypatch.setattr(queue_module, "_get_pool", get_pool)
    await ArqJobQueue(progress).enqueue_trip_generation(trip_id, user_id)
    assert (await progress.snapshot(trip_id)).stage == GenerationStage.STARTED


async def test_enqueue_failure_closes_progress_as_failed(monkeypatch):
    import src.infrastructure.jobs.queue as queue_module

    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    progress = RedisGenerationProgress(redis)
    trip_id, user_id = uuid4(), uuid4()

    class Pool:
        async def enqueue_job(self, function, *args):
            raise RuntimeError("queue unavailable")

    async def get_pool():
        return Pool()

    monkeypatch.setattr(queue_module, "_get_pool", get_pool)
    with pytest.raises(RuntimeError):
        await ArqJobQueue(progress).enqueue_trip_generation(trip_id, user_id)
    assert (await progress.snapshot(trip_id)).stage == GenerationStage.FAILED


async def test_progress_publish_failure_does_not_fail_enqueued_job(monkeypatch):
    import src.infrastructure.jobs.queue as queue_module

    class Progress:
        async def claim_run(self, trip_id, run_id):
            return True

        async def publish(self, trip_id, run_id, stage, seq):
            raise RuntimeError("progress unavailable")

    pool = FakePool()

    async def enqueued(function, *args):
        pool.jobs.append((function, args))
        return object()

    pool.enqueue_job = enqueued

    async def get_pool():
        return pool

    monkeypatch.setattr(queue_module, "_get_pool", get_pool)
    await ArqJobQueue(Progress()).enqueue_trip_generation(uuid4(), uuid4())
    assert len(pool.jobs) == 1


async def test_duplicate_arq_job_does_not_report_queued(monkeypatch):
    import src.infrastructure.jobs.queue as queue_module

    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    progress = RedisGenerationProgress(redis)
    trip_id = uuid4()

    class Pool:
        async def enqueue_job(self, function, *args):
            return None

    async def get_pool():
        return Pool()

    monkeypatch.setattr(queue_module, "_get_pool", get_pool)
    with pytest.raises(RuntimeError):
        await ArqJobQueue(progress).enqueue_trip_generation(trip_id, uuid4())
    assert (await progress.snapshot(trip_id)).stage == GenerationStage.FAILED


async def test_progress_claim_outage_does_not_block_enqueue(monkeypatch):
    import src.infrastructure.jobs.queue as queue_module

    class Progress:
        async def claim_run(self, trip_id, run_id):
            raise RuntimeError("progress redis unavailable")

        async def publish(self, trip_id, run_id, stage, seq):
            raise RuntimeError("progress redis unavailable")

    pool = FakePool()

    async def enqueue_job(function, *args):
        pool.jobs.append((function, args))
        return object()

    pool.enqueue_job = enqueue_job

    async def get_pool():
        return pool

    monkeypatch.setattr(queue_module, "_get_pool", get_pool)
    await ArqJobQueue(Progress()).enqueue_trip_generation(uuid4(), uuid4())
    assert len(pool.jobs) == 1


async def test_job_queue_enqueues(monkeypatch):
    import src.infrastructure.jobs.queue as queue_module

    pool = FakePool()

    async def fake_get_pool():
        return pool

    monkeypatch.setattr(queue_module, "_get_pool", fake_get_pool)
    monkeypatch.setattr(queue_module, "inject_trace_context", lambda: {})

    trip_id = uuid4()
    user_id = uuid4()
    await ArqJobQueue().enqueue_trip_generation(trip_id, user_id)

    assert pool.jobs == [
        ("generate_itinerary", (str(trip_id), str(user_id), {}))
    ]


async def test_job_queue_propagates_current_trace_context(monkeypatch):
    """Removing carrier injection would split the HTTP and worker traces."""
    import src.infrastructure.jobs.queue as queue_module

    pool = FakePool()

    async def fake_get_pool():
        return pool

    provider = TracerProvider()
    tracer = provider.get_tracer("test")
    monkeypatch.setattr(queue_module, "_get_pool", fake_get_pool)
    monkeypatch.setattr(queue_module, "tracer", tracer, raising=False)

    trip_id = uuid4()
    user_id = uuid4()
    with tracer.start_as_current_span("http request") as request_span:
        await ArqJobQueue().enqueue_trip_generation(trip_id, user_id)

    _, args = pool.jobs[0]
    carrier = args[2]
    assert set(carrier) <= {"traceparent", "tracestate"}
    assert carrier["traceparent"].split("-")[1] == format(
        request_span.get_span_context().trace_id, "032x"
    )


async def test_status_publisher_publishes(monkeypatch):
    import src.infrastructure.jobs.publisher as publisher_module

    monkeypatch.setattr(publisher_module, "inject_trace_context", lambda: {})
    fake = FakeRedis()
    publisher = RedisStatusPublisher(cast(Redis, fake))
    trip_id = uuid4()

    await publisher.publish(trip_id, TripStatus.GENERATED)

    assert fake.published == [
        (
            f"trip:{trip_id}:status",
            json.dumps(
                {"trip_id": str(trip_id), "status": "GENERATED", "failed": False}
            ),
        )
    ]


async def test_status_publisher_publishes_failed_flag(monkeypatch):
    """生成失败（含被取消）时须带 failed=True，前端据此退出「生成中」态。"""
    import src.infrastructure.jobs.publisher as publisher_module

    monkeypatch.setattr(publisher_module, "inject_trace_context", lambda: {})
    fake = FakeRedis()
    publisher = RedisStatusPublisher(cast(Redis, fake))
    trip_id = uuid4()

    await publisher.publish(trip_id, TripStatus.PLANNING, failed=True)

    assert fake.published == [
        (
            f"trip:{trip_id}:status",
            json.dumps(
                {"trip_id": str(trip_id), "status": "PLANNING", "failed": True}
            ),
        )
    ]


async def test_status_publisher_injects_trace_context(monkeypatch):
    """Removing the carrier would make SSE delivery unrelated to generation."""
    import src.infrastructure.jobs.publisher as publisher_module

    fake = FakeRedis()
    provider = TracerProvider()
    tracer = provider.get_tracer("test")
    monkeypatch.setattr(publisher_module, "tracer", tracer, raising=False)
    publisher = RedisStatusPublisher(cast(Redis, fake))
    trip_id = uuid4()

    with tracer.start_as_current_span("generation"):
        await publisher.publish(trip_id, TripStatus.GENERATED)

    payload = json.loads(fake.published[0][1])
    assert set(payload["trace"]) <= {"traceparent", "tracestate"}
    assert payload["trace"]["traceparent"].startswith("00-")
