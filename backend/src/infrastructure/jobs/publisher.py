import json
from uuid import UUID

import redis.asyncio as aioredis
from opentelemetry import trace
from opentelemetry.trace import SpanKind, Status, StatusCode

from src.domain.entities.trip import TripStatus
from src.domain.interfaces.status_publisher import StatusPublisher
from src.infrastructure.observability.tracing import TRIP_ID, inject_trace_context

tracer = trace.get_tracer(__name__)


class RedisStatusPublisher(StatusPublisher):
    def __init__(self, redis: aioredis.Redis | None = None) -> None:
        from src.infrastructure.runtime_resources import get_business_redis
        self._redis = redis or get_business_redis()

    @staticmethod
    def channel(trip_id: UUID) -> str:
        return f"trip:{trip_id}:status"

    async def publish(
        self, trip_id: UUID, status: TripStatus, failed: bool = False,
        run_id: UUID | None = None, operation_state: str | None = None,
    ) -> None:
        with tracer.start_as_current_span(
            "publish trip.status",
            kind=SpanKind.PRODUCER,
            record_exception=False,
            attributes={
                "messaging.system": "redis",
                "messaging.destination.name": "trip:{trip_id}:status",
                "messaging.operation.type": "send",
                TRIP_ID: str(trip_id),
            },
        ) as span:
            payload: dict[str, object] = {
                "trip_id": str(trip_id),
                "status": status.value,
                "failed": failed,
            }
            if operation_state is not None:
                payload["operation_state"] = operation_state
            if run_id is not None:
                payload["run_id"] = str(run_id)
            carrier = inject_trace_context()
            if carrier:
                payload["trace"] = carrier
            try:
                await self._redis.publish(self.channel(trip_id), json.dumps(payload))
            except Exception:
                span.set_attribute("error.type", "redis")
                span.set_status(Status(StatusCode.ERROR))
                raise
