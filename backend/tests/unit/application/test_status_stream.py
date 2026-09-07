import json
from typing import cast
from uuid import uuid4

import fakeredis.aioredis
import pytest

from src.application.use_cases.trip_use_cases import TripUseCases
from src.domain.entities.trip import TripStatus
from src.presentation.routes.trips import _status_stream


class StubTrip:
    def __init__(self, status):
        self.status = status


class StubTrips:
    def __init__(self, status):
        self.status = status

    async def get_trip(self, trip_id, user_id):
        return StubTrip(self.status)


async def test_status_stream_forwards_transition():
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    trip_id = uuid4()
    stream = _status_stream(trip_id, uuid4(), cast("TripUseCases", StubTrips(TripStatus.PLANNING)), redis)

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
    stream = _status_stream(uuid4(), uuid4(), cast("TripUseCases", StubTrips(TripStatus.GENERATED)), redis)

    first = await anext(stream)
    assert '"status": "GENERATED"' in first

    with pytest.raises(StopAsyncIteration):
        await anext(stream)  # 首查即为终态，补发后关闭
