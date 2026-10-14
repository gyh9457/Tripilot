"""Bounded dependency checks shared by API and Worker readiness."""
import asyncio

from redis.asyncio import from_url
from sqlalchemy import text

from src.infrastructure.config import settings
from src.infrastructure.persistence.database import get_engine

DEPENDENCY_TIMEOUT_SECONDS = 3


async def check_dependencies() -> None:
    async with asyncio.timeout(DEPENDENCY_TIMEOUT_SECONDS):
        async with get_engine().connect() as connection:
            await connection.execute(text("SELECT 1"))
        redis = from_url(settings.redis_url, socket_connect_timeout=1, socket_timeout=1)
        try:
            await redis.ping()
        finally:
            await redis.aclose()
