"""Atomic Redis snapshot and Pub/Sub publication of generation progress."""

import json
from datetime import UTC, datetime
from uuid import UUID

import redis.asyncio as aioredis
from opentelemetry import trace
from redis.exceptions import WatchError

from src.domain.value_objects.generation_progress import GenerationProgressEvent, GenerationStage
from src.infrastructure.config import settings
from src.infrastructure.observability.tracing import TRIP_ID

tracer = trace.get_tracer(__name__)


class RedisGenerationProgress:
    def __init__(
        self, redis: aioredis.Redis | None = None,
        *, active_ttl_seconds: int | None = None,
        terminal_ttl_seconds: int | None = None,
    ) -> None:
        from src.infrastructure.runtime_resources import get_business_redis
        self.redis = redis or get_business_redis()
        self.active_ttl_seconds = (
            settings.progress_active_ttl_seconds
            if active_ttl_seconds is None else active_ttl_seconds
        )
        self.terminal_ttl_seconds = (
            settings.progress_terminal_ttl_seconds
            if terminal_ttl_seconds is None else terminal_ttl_seconds
        )

    @staticmethod
    def channel(trip_id: UUID) -> str:
        return f"trip:{trip_id}:progress"

    @staticmethod
    def snapshot_key(trip_id: UUID) -> str:
        return f"trip:{trip_id}:progress:latest"

    @staticmethod
    def run_key(trip_id: UUID) -> str:
        return f"trip:{trip_id}:progress:run"

    @staticmethod
    def draft_channel(trip_id: UUID) -> str:
        return f"trip:{trip_id}:draft"

    @staticmethod
    def _draft_key(trip_id: UUID, run_id: UUID) -> str:
        return f"trip:{trip_id}:draft:{run_id}"

    async def publish_draft(
        self, trip_id: UUID, run_id: UUID, seq: int, days: list[dict],
    ) -> bool:
        run_key = self.run_key(trip_id)
        progress_key = self.snapshot_key(trip_id)
        draft_key = self._draft_key(trip_id, run_id)
        encoded = json.dumps({
            "trip_id": str(trip_id), "run_id": str(run_id), "seq": seq, "days": days,
        }, ensure_ascii=False)
        while True:
            async with self.redis.pipeline(transaction=True) as pipe:
                try:
                    await pipe.watch(run_key, progress_key, draft_key)
                    if await pipe.get(run_key) != str(run_id):
                        return False
                    status = await pipe.get(progress_key)
                    if status and json.loads(status)["stage"] in {"completed", "failed"}:
                        return False
                    previous = await pipe.get(draft_key)
                    if previous and json.loads(previous)["seq"] >= seq:
                        return False
                    pipe.multi()
                    pipe.set(draft_key, encoded, ex=settings.planning_job_timeout_seconds)
                    pipe.publish(self.draft_channel(trip_id), encoded)
                    await pipe.execute()
                    return True
                except WatchError:
                    continue

    async def draft_snapshot(self, trip_id: UUID, run_id: UUID) -> dict | None:
        raw = await self.redis.get(self._draft_key(trip_id, run_id))
        return json.loads(raw) if raw else None

    async def clear_draft(self, trip_id: UUID, run_id: UUID) -> None:
        await self.redis.delete(self._draft_key(trip_id, run_id))

    async def claim_run(self, trip_id: UUID, run_id: UUID) -> bool:
        key = self.run_key(trip_id)
        while True:
            async with self.redis.pipeline(transaction=True) as pipe:
                try:
                    await pipe.watch(key)
                    current = await pipe.get(key)
                    if current is not None and current >= str(run_id):
                        return False
                    pipe.multi()
                    pipe.set(key, str(run_id), ex=self.active_ttl_seconds)
                    pipe.delete(self.snapshot_key(trip_id))
                    await pipe.execute()
                    return True
                except WatchError:
                    continue

    async def is_current(self, trip_id: UUID, run_id: UUID) -> bool:
        return await self.redis.get(self.run_key(trip_id)) == str(run_id)

    async def current_run(self, trip_id: UUID) -> UUID | None:
        value = await self.redis.get(self.run_key(trip_id))
        return UUID(value) if value else None

    async def publish(
        self, trip_id: UUID, run_id: UUID, stage: GenerationStage, seq: int
    ) -> bool:
        run_key = self.run_key(trip_id)
        snapshot_key = self.snapshot_key(trip_id)
        while True:
            async with self.redis.pipeline(transaction=True) as pipe:
                try:
                    await pipe.watch(run_key, snapshot_key)
                    if await pipe.get(run_key) != str(run_id):
                        return False
                    raw = await pipe.get(snapshot_key)
                    if raw is not None:
                        previous = json.loads(raw)
                        if (
                            previous["run_id"] != str(run_id)
                            or previous["seq"] >= seq
                            or previous["stage"] in {"completed", "failed"}
                        ):
                            return False
                    event = GenerationProgressEvent(
                        trip_id, run_id, stage, seq, datetime.now(UTC).isoformat()
                    )
                    encoded = json.dumps(event.to_dict())
                    ttl = (self.terminal_ttl_seconds if stage in {
                        GenerationStage.COMPLETED, GenerationStage.FAILED
                    } else self.active_ttl_seconds)
                    pipe.multi()
                    pipe.set(run_key, str(run_id), ex=ttl)
                    pipe.set(snapshot_key, encoded, ex=ttl)
                    pipe.publish(self.channel(trip_id), encoded)
                    await pipe.execute()
                    trace.get_current_span().add_event(
                        "trip.progress", {TRIP_ID: str(trip_id), "stage": stage.value}
                    )
                    return True
                except WatchError:
                    continue

    async def snapshot(self, trip_id: UUID) -> GenerationProgressEvent | None:
        raw = await self.redis.get(self.snapshot_key(trip_id))
        if raw is None:
            return None
        data = json.loads(raw)
        return GenerationProgressEvent(
            UUID(data["trip_id"]), UUID(data["run_id"]),
            GenerationStage(data["stage"]), data["seq"], data["occurred_at"],
        )
