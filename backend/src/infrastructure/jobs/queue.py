import asyncio
from uuid import UUID, uuid5, uuid7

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
_pool_lock = asyncio.Lock()


async def _get_pool() -> ArqRedis:
    global _pool
    async with _pool_lock:
        if _pool is None:
            config = RedisSettings.from_dsn(settings.redis_url)
            config.max_connections = settings.redis_arq_pool_size
            config.conn_timeout = settings.redis_socket_timeout_seconds
            _pool = await create_pool(config)
    return _pool


class ArqJobQueue(JobQueue):
    def __init__(self, progress: RedisGenerationProgress | None = None) -> None:
        self.progress = progress

    async def enqueue_trip_generation(self, trip_id: UUID, user_id: UUID,
                                      context: PlanningContext | None = None, *, run_id: UUID | None = None) -> None:
        if run_id is not None:
            await self._enqueue_run(trip_id, user_id, context, run_id)
            return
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


    async def _enqueue_run(self, trip_id, user_id, context, run_id):
        async with asyncio.timeout(settings.planning_enqueue_timeout_seconds):
            pool = await _get_pool()
            if self.progress is not None:
                try:
                    await self.progress.claim_run(trip_id, run_id)
                except Exception:  # noqa: BLE001, S110 - Redis progress cannot change durable dispatch truth.
                    pass
            # Capture the actual dispatch boundary before a worker can claim the job.
            from src.application.planning_activity import ActivityRecorder
            from src.infrastructure.persistence.planning_activity import SQLPlanningActivity
            await ActivityRecorder(SQLPlanningActivity(), run_id).emit(
                uuid5(run_id, 'queued'), 'phase', 'queued', 'running')
            job = await pool.enqueue_job("generate_itinerary", str(trip_id), str(user_id),
                inject_trace_context(), context, str(run_id), _job_id=str(run_id),
                _expires=settings.planning_queue_timeout_seconds)
            if job is None:
                # A duplicate is reusable only when its exact serialized job/result exists.
                from arq.constants import job_key_prefix, result_key_prefix
                from arq.jobs import deserialize_job, deserialize_result
                raw = await pool.get(job_key_prefix + str(run_id))
                if raw is not None:
                    definition = deserialize_job(raw)
                    valid = definition[0] == "generate_itinerary" and definition[1][:2] == (str(trip_id), str(user_id)) and definition[1][-1] == str(run_id)
                else:
                    raw = await pool.get(result_key_prefix + str(run_id))
                    result = deserialize_result(raw) if raw is not None else None
                    valid = result is not None and result.function == "generate_itinerary" and result.args[:2] == (str(trip_id), str(user_id)) and result.args[-1] == str(run_id)
                if not valid:
                    from src.domain.exceptions import PlanningAdmissionError
                    raise PlanningAdmissionError("admission_unavailable", run_id=run_id)
            if self.progress is not None:
                try:
                    await self.progress.publish(trip_id, run_id, GenerationStage.QUEUED, 0)
                except Exception:  # noqa: BLE001, S110 - Redis progress cannot change durable dispatch truth.
                    pass


async def close_queue_pool():
    global _pool
    async with _pool_lock:
        if _pool is not None:
            await _pool.aclose()
            _pool = None
