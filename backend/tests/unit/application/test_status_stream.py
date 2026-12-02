import contextlib
import json
from typing import cast
from uuid import uuid4
from uuid import uuid7

import fakeredis.aioredis
import pytest
from opentelemetry.context import Context
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from src.application.use_cases.trip_use_cases import TripUseCases
from src.domain.entities.trip import TripStatus
from src.infrastructure.observability.tracing import inject_trace_context
from src.infrastructure.jobs.progress import RedisGenerationProgress
from src.domain.value_objects.generation_progress import GenerationStage
from src.presentation.routes.trips import _status_stream


class StubTrip:
    def __init__(self, status):
        self.status = status
        self.created_at = None


class StubTrips:
    def __init__(self, status):
        self.status = status

    async def get_trip(self, trip_id, user_id):
        return StubTrip(self.status)


async def test_status_stream_forwards_transition():
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    trip_id = uuid4()
    stream = _status_stream(
        trip_id,
        uuid4(),
        cast("TripUseCases", StubTrips(TripStatus.PLANNING)),
        redis,
    )

    first = await anext(stream)
    assert '"status": "PLANNING"' in first

    await redis.publish(
        f"trip:{trip_id}:status",
        json.dumps({"trip_id": str(trip_id), "status": "GENERATED"}),
    )

    second = await anext(stream)
    assert '"status": "GENERATED"' in second

    with pytest.raises(StopAsyncIteration):
        await anext(stream)  # 终态后流关闭


async def test_status_stream_terminal_closes_immediately():
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    stream = _status_stream(
        uuid4(),
        uuid4(),
        cast("TripUseCases", StubTrips(TripStatus.GENERATED)),
        redis,
    )

    first = await anext(stream)
    assert '"status": "GENERATED"' in first

    with pytest.raises(StopAsyncIteration):
        await anext(stream)  # 首查即为终态，补发后关闭


async def test_generated_trip_with_active_partial_run_keeps_stream_open():
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    from src.domain.interfaces.planning_operations import PlanningOperation
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    trip_id, run_id, operation_id = uuid4(), uuid7(), uuid4()
    op = PlanningOperation(operation_id, "running", trip_id, run_id,
                           revision={"mode": "partial"})
    trips = SimpleNamespace(get_trip=AsyncMock(return_value=SimpleNamespace(
        status=TripStatus.GENERATED, created_at=None, run_id=run_id, operation_id=operation_id)),
        planning=SimpleNamespace(operations=SimpleNamespace(get=AsyncMock(return_value=op))))
    progress = RedisGenerationProgress(redis)
    await progress.claim_run(trip_id, run_id)
    await progress.publish(trip_id, run_id, GenerationStage.VALIDATING, 2)
    stream = _status_stream(trip_id, uuid4(), trips, redis)
    first = await anext(stream)
    assert '"operation_state": "running"' in first
    assert '"run_id"' in first
    assert '"stage": "validating"' in await anext(stream)
    await redis.publish(f"trip:{trip_id}:status", json.dumps({"trip_id": str(trip_id),
        "status": "GENERATED", "run_id": str(run_id), "operation_state": "succeeded"}))
    assert '"operation_state": "succeeded"' in await anext(stream)
    with pytest.raises(StopAsyncIteration):
        await anext(stream)


async def test_status_stream_recovers_latest_progress_on_subscription():
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    trip_id, run_id = uuid4(), uuid7()
    progress = RedisGenerationProgress(redis)
    await progress.claim_run(trip_id, run_id)
    await progress.publish(trip_id, run_id, GenerationStage.VALIDATING, 3)
    stream = _status_stream(trip_id, uuid4(), cast("TripUseCases", StubTrips(TripStatus.PLANNING)), redis)
    await anext(stream)
    event = await anext(stream)
    assert 'event: progress' in event
    assert '"stage": "validating"' in event
    await stream.aclose()


async def test_status_stream_ignores_duplicate_and_old_run_progress():
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    trip_id, old_run, new_run = uuid4(), uuid7(), uuid7()
    progress = RedisGenerationProgress(redis)
    await progress.claim_run(trip_id, old_run)
    await progress.claim_run(trip_id, new_run)
    await progress.publish(trip_id, new_run, GenerationStage.GENERATING, 2)
    stream = _status_stream(trip_id, uuid4(), cast("TripUseCases", StubTrips(TripStatus.PLANNING)), redis)
    await anext(stream)
    assert '"seq": 2' in await anext(stream)
    for run_id, seq in ((old_run, 9), (new_run, 2), (new_run, 1)):
        await redis.publish(progress.channel(trip_id), json.dumps({
            "trip_id": str(trip_id), "run_id": str(run_id), "stage": "generating",
            "seq": seq, "occurred_at": "2026-01-01T00:00:00+00:00",
        }))
    await progress.publish(trip_id, new_run, GenerationStage.VALIDATING, 3)
    assert '"stage": "validating"' in await anext(stream)
    await redis.publish(f"trip:{trip_id}:status", json.dumps({
        "trip_id": str(trip_id), "status": "PLANNING", "failed": True,
        "run_id": str(old_run),
    }))
    await redis.publish(f"trip:{trip_id}:status", json.dumps({
        "trip_id": str(trip_id), "status": "GENERATED", "run_id": str(new_run),
    }))
    assert '"status": "GENERATED"' in await anext(stream)


async def test_status_stream_deduplicates_publish_between_subscribe_and_snapshot():
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    trip_id, run_id = uuid4(), uuid7()
    progress = RedisGenerationProgress(redis)
    await progress.claim_run(trip_id, run_id)

    class Trips(StubTrips):
        async def get_trip(self, trip_id, user_id):
            await progress.publish(trip_id, run_id, GenerationStage.GENERATING, 1)
            return StubTrip(TripStatus.PLANNING)

    stream = _status_stream(trip_id, uuid4(), cast("TripUseCases", Trips(TripStatus.PLANNING)), redis)
    await anext(stream)
    assert '"seq": 1' in await anext(stream)
    await progress.publish(trip_id, run_id, GenerationStage.VALIDATING, 2)
    assert '"seq": 2' in await anext(stream)
    await stream.aclose()


async def test_status_stream_skips_snapshot_superseded_during_read(monkeypatch):
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    trip_id, old_run, new_run = uuid4(), uuid7(), uuid7()
    progress = RedisGenerationProgress(redis)
    await progress.claim_run(trip_id, old_run)
    await progress.publish(trip_id, old_run, GenerationStage.VALIDATING, 2)
    original_snapshot = RedisGenerationProgress.snapshot

    async def racing_snapshot(self, trip_id):
        stale = await original_snapshot(self, trip_id)
        await self.claim_run(trip_id, new_run)
        await self.publish(trip_id, new_run, GenerationStage.QUEUED, 0)
        return stale

    monkeypatch.setattr(RedisGenerationProgress, "snapshot", racing_snapshot)
    stream = _status_stream(trip_id, uuid4(), cast("TripUseCases", StubTrips(TripStatus.PLANNING)), redis)
    await anext(stream)
    event = await anext(stream)
    assert '"run_id": "' + str(new_run) + '"' in event
    await stream.aclose()


async def test_status_stream_links_delivery_to_publisher_trace(monkeypatch):
    """Dropping the link would hide which generation produced an SSE event."""
    import src.presentation.routes.trips as trips_module

    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    tracer = provider.get_tracer("test")
    monkeypatch.setattr(trips_module, "tracer", tracer)
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    trip_id = uuid4()
    stream = _status_stream(
        trip_id,
        uuid4(),
        cast("TripUseCases", StubTrips(TripStatus.PLANNING)),
        redis,
    )

    with tracer.start_as_current_span("sse request") as sse_span:
        await anext(stream)
        with tracer.start_as_current_span("publisher", context=Context()) as publisher:
            carrier = inject_trace_context()
        await redis.publish(
            f"trip:{trip_id}:status",
            json.dumps(
                {
                    "trip_id": str(trip_id),
                    "status": "GENERATED",
                    "trace": carrier,
                }
            ),
        )
        event = await anext(stream)

    assert '"trace"' not in event
    delivery = next(
        span for span in exporter.get_finished_spans() if span.name == "deliver trip.status"
    )
    assert delivery.parent is not None
    assert delivery.parent.span_id == sse_span.get_span_context().span_id
    assert delivery.links[0].context.trace_id == publisher.get_span_context().trace_id


async def test_status_stream_uses_database_run_when_redis_snapshot_is_old():
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    trip_id, old_run, current_run = uuid4(), uuid7(), uuid7()
    progress = RedisGenerationProgress(redis)
    await progress.claim_run(trip_id, old_run)
    await progress.publish(trip_id, old_run, GenerationStage.COMPLETED, 4)
    class CurrentTrips:
        async def get_trip(self, trip_id, user_id):
            trip = StubTrip(TripStatus.PLANNING)
            trip.run_id = current_run
            return trip
    stream = _status_stream(trip_id, uuid4(), CurrentTrips(), redis)
    await anext(stream)
    await redis.publish(f"trip:{trip_id}:status", json.dumps({"trip_id": str(trip_id), "run_id": str(current_run), "status": "GENERATED"}))
    result = await anext(stream)
    assert 'event: status' in result
    assert '"status": "GENERATED"' in result
    await stream.aclose()


async def test_activity_stream_preserves_independent_out_of_order_seq_and_isolates_run():
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    trip_id,run_id=uuid4(),uuid7()
    progress=RedisGenerationProgress(redis)
    await progress.claim_run(trip_id,run_id)
    stream=_status_stream(trip_id,uuid4(),cast('TripUseCases',StubTrips(TripStatus.PLANNING)),redis)
    await anext(stream)
    from datetime import UTC,datetime
    from src.domain.value_objects.planning_activity import PlanningActivityEvent
    def event(run,seq):
        return PlanningActivityEvent(uuid4(),trip_id,uuid4(),run,uuid4(),seq,'tool','place_search','running',datetime.now(UTC).isoformat()).to_dict()
    await redis.publish(f'trip:{trip_id}:activity',json.dumps(event(uuid7(),99)))
    await redis.publish(f'trip:{trip_id}:activity',json.dumps(event(run_id,4)))
    # Final status bounds a missing-feature failure instead of hanging on an
    # unsubscribed channel.
    await redis.publish(f'trip:{trip_id}:status',json.dumps({'trip_id':str(trip_id),'status':'GENERATED','run_id':str(run_id)}))
    message=await anext(stream)
    assert 'event: activity' in message and '"seq": 4' in message
    await stream.aclose()


async def test_status_stream_replays_latest_draft_and_forwards_repair_only_for_current_run():
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    trip_id, run_id = uuid4(), uuid7()
    progress = RedisGenerationProgress(redis)
    await progress.claim_run(trip_id, run_id)
    original = [{"day_number": 1, "items": [{"name": "浅草寺"}]}]
    repaired = [{"day_number": 1, "items": [{"name": "明治神宫"}]}]
    assert await progress.publish_draft(trip_id, run_id, 1, original)

    async with contextlib.aclosing(_status_stream(
        trip_id, uuid4(), cast("TripUseCases", StubTrips(TripStatus.PLANNING)), redis,
    )) as stream:
        assert (await anext(stream)).startswith("event: status")
        snapshot = await anext(stream)
        assert snapshot.startswith("event: draft")
        assert json.loads(snapshot.split("data: ")[1])["days"] == original
        assert not await progress.publish_draft(trip_id, uuid7(), 2, original)
        assert not await progress.publish_draft(trip_id, run_id, 1, original)
        assert await progress.publish_draft(trip_id, run_id, 2, repaired)
        assert json.loads((await anext(stream)).split("data: ")[1])["days"] == repaired
        await progress.publish(trip_id, run_id, GenerationStage.COMPLETED, 3)
        assert (await anext(stream)).startswith("event: progress")
        assert '"operation_state": "succeeded"' in await anext(stream)
        assert not await progress.publish_draft(trip_id, run_id, 4, repaired)
        with pytest.raises(StopAsyncIteration):
            await anext(stream)
