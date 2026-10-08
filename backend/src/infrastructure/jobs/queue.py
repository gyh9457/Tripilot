from uuid import UUID, uuid7

from arq import create_pool
from arq.connections import ArqRedis, RedisSettings
from opentelemetry import trace
from opentelemetry.trace import SpanKind, Status, StatusCode

from src.domain.interfaces.job_queue import JobQueue
from src.domain.value_objects.planning_context import PlanningContext
from src.infrastructure.config import settings
from src.domain.value_objects.generation_progress import GenerationStage
from src.infrastructure.jobs.progress import RedisGenerationProgress
from src.infrastructure.observability.tracing import TRIP_ID, inject_trace_context

tracer = trace.get_tracer(__name__)

_pool: ArqRedis | None = None


async def _get_pool() -> ArqRedis:
    global _pool
    if _pool is None:
        _pool = await create_pool(RedisSettings.from_dsn(settings.redis_url))
    return _pool


class ArqJobQueue(JobQueue):
    def __init__(self, progress: RedisGenerationProgress | None = None) -> None:
        self.progress = progress

    async def enqueue_trip_generation(self, trip_id: UUID, user_id: UUID,
                                      context: PlanningContext | None = None) -> None:
        with tracer.start_as_current_span(
            "enqueue generate_itinerary",
            kind=SpanKind.PRODUCER,
            record_exception=False,
            attributes={
                "messaging.system": "redis",
                "messaging.destination.name": "arq:queue",
                "messaging.operation.type": "send",
                TRIP_ID: str(trip_id),
            },
        ) as span:
            run_id: UUID | None = None
            try:
                carrier = inject_trace_context()
                pool = await _get_pool()
                args = ("generate_itinerary", str(trip_id), str(user_id), carrier)
                if self.progress is None:
                    await pool.enqueue_job(*args, context) if context is not None else await pool.enqueue_job(*args)
                else:
                    run_id = uuid7()
                    try:
                        claimed = await self.progress.claim_run(trip_id, run_id)
                    except Exception:
                        claimed = True
                        span.add_event("trip.progress.error", {"stage": "queued"})
                    if not claimed:
                        raise RuntimeError("a newer generation run already exists")
                    job = await pool.enqueue_job(*args, context, str(run_id))
                    if job is None:
                        raise RuntimeError("generation job was not enqueued")
            except Exception:
                if run_id is not None and self.progress is not None:
                    try:
                        await self.progress.publish(trip_id, run_id, GenerationStage.FAILED, 1)
                    except Exception:
                        pass
                span.set_attribute("error.type", "queue")
                span.set_status(Status(StatusCode.ERROR))
                raise
            if run_id is not None and self.progress is not None:
                try:
                    await self.progress.publish(trip_id, run_id, GenerationStage.QUEUED, 0)
                except Exception:
                    span.add_event("trip.progress.error", {"stage": "queued"})
