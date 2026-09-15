import json
from typing import cast
from uuid import uuid4

from redis.asyncio import Redis

from src.domain.entities.trip import TripStatus
from src.infrastructure.jobs.publisher import RedisStatusPublisher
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


async def test_job_queue_enqueues(monkeypatch):
    import src.infrastructure.jobs.queue as queue_module

    pool = FakePool()

    async def fake_get_pool():
        return pool

    monkeypatch.setattr(queue_module, "_get_pool", fake_get_pool)

    trip_id = uuid4()
    user_id = uuid4()
    await ArqJobQueue().enqueue_trip_generation(trip_id, user_id)

    assert pool.jobs == [("generate_itinerary", (str(trip_id), str(user_id)))]


async def test_status_publisher_publishes():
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


async def test_status_publisher_publishes_failed_flag():
    """生成失败（含被取消）时须带 failed=True，前端据此退出「生成中」态。"""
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
