import json
from uuid import uuid7

import fakeredis.aioredis
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from src.domain.value_objects.generation_progress import GenerationStage
from src.infrastructure.jobs.progress import RedisGenerationProgress


async def test_claim_publish_and_snapshot_expose_only_safe_fields():
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    progress = RedisGenerationProgress(redis)
    trip_id = uuid7()
    run_id = uuid7()
    pubsub = redis.pubsub()
    await pubsub.subscribe(progress.channel(trip_id))

    assert await progress.claim_run(trip_id, run_id)
    assert await progress.publish(trip_id, run_id, GenerationStage.QUEUED, 0)
    event = await progress.snapshot(trip_id)
    assert event is not None
    assert event.stage == GenerationStage.QUEUED
    assert event.seq == 0
    assert set(event.to_dict()) == {"trip_id", "run_id", "stage", "seq", "occurred_at"}
    assert await redis.ttl(progress.snapshot_key(trip_id)) > 0
    async for message in pubsub.listen():
        if message["type"] == "message":
            assert set(json.loads(message["data"])) == {"trip_id", "run_id", "stage", "seq", "occurred_at"}
            break
    await pubsub.aclose()


async def test_new_run_rejects_old_duplicate_and_out_of_order_events():
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    progress = RedisGenerationProgress(redis)
    trip_id = uuid7()
    old_run, new_run = uuid7(), uuid7()
    assert await progress.claim_run(trip_id, old_run)
    assert await progress.publish(trip_id, old_run, GenerationStage.VALIDATING, 3)
    assert await progress.claim_run(trip_id, new_run)
    assert not await progress.publish(trip_id, old_run, GenerationStage.COMPLETED, 4)
    assert await progress.publish(trip_id, new_run, GenerationStage.STARTED, 1)
    assert not await progress.publish(trip_id, new_run, GenerationStage.QUEUED, 0)
    assert not await progress.publish(trip_id, new_run, GenerationStage.GENERATING, 1)
    assert not await progress.claim_run(trip_id, old_run)
    assert (await progress.snapshot(trip_id)).stage == GenerationStage.STARTED


async def test_terminal_event_cannot_be_replaced_by_late_stage():
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    progress = RedisGenerationProgress(redis)
    trip_id, run_id = uuid7(), uuid7()
    await progress.claim_run(trip_id, run_id)
    assert await progress.publish(trip_id, run_id, GenerationStage.FAILED, 2)
    assert not await progress.publish(trip_id, run_id, GenerationStage.SAVING, 3)
    assert (await progress.snapshot(trip_id)).stage == GenerationStage.FAILED


async def test_active_and_terminal_progress_have_separate_ttls():
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    progress = RedisGenerationProgress(redis, active_ttl_seconds=7200,
                                       terminal_ttl_seconds=3600)
    trip_id, run_id = uuid7(), uuid7()
    await progress.claim_run(trip_id, run_id)
    assert await redis.ttl(progress.run_key(trip_id)) == 7200

    await progress.publish(trip_id, run_id, GenerationStage.GENERATING, 1)
    assert await redis.ttl(progress.run_key(trip_id)) == 7200
    assert await redis.ttl(progress.snapshot_key(trip_id)) == 7200

    await progress.publish(trip_id, run_id, GenerationStage.COMPLETED, 2)
    assert await redis.ttl(progress.run_key(trip_id)) == 3600
    assert await redis.ttl(progress.snapshot_key(trip_id)) == 3600


async def test_progress_frame_and_span_exclude_sensitive_content():
    secret = "PROMPT_SECRET_TOOL_RESULT_TOKEN"
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    progress = RedisGenerationProgress(redis)
    trip_id, run_id = uuid7(), uuid7()
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    await progress.claim_run(trip_id, run_id)
    with provider.get_tracer("test").start_as_current_span("generation"):
        await progress.publish(trip_id, run_id, GenerationStage.GENERATING, 1)
    raw = await redis.get(progress.snapshot_key(trip_id))
    assert secret not in raw
    assert set(json.loads(raw)) == {"trip_id", "run_id", "stage", "seq", "occurred_at"}
    assert secret not in str(exporter.get_finished_spans())
