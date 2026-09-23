import json
from typing import cast
from uuid import uuid4

import fakeredis.aioredis
import pytest
from opentelemetry.context import Context
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from src.application.use_cases.trip_use_cases import TripUseCases
from src.domain.entities.trip import TripStatus
from src.infrastructure.observability.tracing import inject_trace_context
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
