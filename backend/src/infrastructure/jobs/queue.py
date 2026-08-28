from uuid import UUID

from arq import create_pool
from arq.connections import ArqRedis, RedisSettings

from src.domain.interfaces.job_queue import JobQueue
from src.infrastructure.config import settings

_pool: ArqRedis | None = None


async def _get_pool() -> ArqRedis:
    global _pool
    if _pool is None:
        _pool = await create_pool(RedisSettings.from_dsn(settings.redis_url))
    return _pool


class ArqJobQueue(JobQueue):
    async def enqueue_trip_generation(self, trip_id: UUID, user_id: UUID) -> None:
        pool = await _get_pool()
        await pool.enqueue_job("generate_itinerary", str(trip_id), str(user_id))
