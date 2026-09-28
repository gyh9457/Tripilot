from uuid import UUID

from arq import create_pool
from arq.connections import ArqRedis, RedisSettings
from opentelemetry import trace
from opentelemetry.trace import SpanKind, Status, StatusCode

from src.domain.interfaces.job_queue import JobQueue
from src.domain.value_objects.planning_context import PlanningContext
from src.infrastructure.config import settings
from src.infrastructure.observability.tracing import TRIP_ID, inject_trace_context

tracer = trace.get_tracer(__name__)

_pool: ArqRedis | None = None


async def _get_pool() -> ArqRedis:
    global _pool
    if _pool is None:
        _pool = await create_pool(RedisSettings.from_dsn(settings.redis_url))
    return _pool


class ArqJobQueue(JobQueue):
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
            try:
                carrier = inject_trace_context()
                pool = await _get_pool()
                args = ("generate_itinerary", str(trip_id), str(user_id), carrier)
                await pool.enqueue_job(*args, context) if context is not None else await pool.enqueue_job(*args)
            except Exception:
                span.set_attribute("error.type", "queue")
                span.set_status(Status(StatusCode.ERROR))
                raise
