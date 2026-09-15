import json
from uuid import UUID

import redis.asyncio as aioredis

from src.domain.entities.trip import TripStatus
from src.domain.interfaces.status_publisher import StatusPublisher
from src.infrastructure.config import settings


class RedisStatusPublisher(StatusPublisher):
    def __init__(self, redis: aioredis.Redis | None = None) -> None:
        self._redis = redis or aioredis.from_url(settings.redis_url, decode_responses=True)

    @staticmethod
    def channel(trip_id: UUID) -> str:
        return f"trip:{trip_id}:status"

    async def publish(
        self, trip_id: UUID, status: TripStatus, failed: bool = False
    ) -> None:
        await self._redis.publish(
            self.channel(trip_id),
            json.dumps(
                {"trip_id": str(trip_id), "status": status.value, "failed": failed}
            ),
        )
