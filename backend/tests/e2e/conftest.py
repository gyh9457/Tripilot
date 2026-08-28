import json

import fakeredis.aioredis
import pytest_asyncio
from fastapi import Depends
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.application.use_cases.auth_use_cases import AuthUseCases
from src.application.use_cases.trip_use_cases import TripUseCases
from src.domain.entities.trip import Day, TripItem, TripStatus
from src.domain.interfaces.job_queue import JobQueue
from src.domain.interfaces.status_publisher import StatusPublisher
from src.domain.services.itinerary_planner import ItineraryPlanner
from src.infrastructure.auth.jwt import JWTTokenService
from src.infrastructure.auth.password import BcryptPasswordHasher
from src.infrastructure.jobs.publisher import RedisStatusPublisher
from src.infrastructure.persistence.database import get_session
from src.infrastructure.persistence.trip_repository import SQLModelTripRepository
from src.infrastructure.persistence.user_repository import SQLModelUserRepository
from src.presentation.app import create_app
from src.presentation.dependencies import (
    get_auth_use_cases,
    get_redis,
    get_trip_use_cases,
)


class FakePlanner(ItineraryPlanner):
    async def generate(self, trip):
        trip.days = [
            Day(
                day_number=1,
                items=[TripItem(type="attraction", name="浅草寺", description="东京最古老的寺庙", order=1)],
            )
        ]
        trip.status = TripStatus.DRAFT
        return trip


class FakeJobQueue(JobQueue):
    def __init__(self):
        self.jobs = []
        self.completer = None

    async def enqueue_trip_generation(self, trip_id, user_id):
        self.jobs.append((trip_id, user_id))

    async def flush(self):
        for trip_id, user_id in self.jobs:
            await self.completer(trip_id, user_id)


class FakeStatusPublisher(StatusPublisher):
    def __init__(self, redis):
        self.redis = redis

    async def publish(self, trip_id, status):
        await self.redis.publish(
            RedisStatusPublisher.channel(trip_id),
            json.dumps({"trip_id": str(trip_id), "status": status.value}),
        )


@pytest_asyncio.fixture
async def client(db_engine):
    app = create_app()
    factory = async_sessionmaker(db_engine, class_=AsyncSession, expire_on_commit=False)
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    queue = FakeJobQueue()
    publisher = FakeStatusPublisher(redis)

    async def complete(trip_id, user_id):
        async with factory() as session:
            uc = TripUseCases(
                trips=SQLModelTripRepository(session),
                planner=FakePlanner(),
                events=publisher,
            )
            await uc.complete_generation(trip_id, user_id)

    queue.completer = complete

    async def override_get_session():
        async with factory() as session:
            yield session

    def override_auth_uc(session: AsyncSession = Depends(get_session)):
        return AuthUseCases(
            users=SQLModelUserRepository(session),
            password_hasher=BcryptPasswordHasher(),
            token_service=JWTTokenService(secret="test-secret"),
        )

    def override_trip_uc(session: AsyncSession = Depends(get_session)):
        return TripUseCases(
            trips=SQLModelTripRepository(session),
            planner=FakePlanner(),
            queue=queue,
            events=publisher,
        )

    def override_redis():
        return redis

    app.dependency_overrides[get_session] = override_get_session
    app.dependency_overrides[get_auth_use_cases] = override_auth_uc
    app.dependency_overrides[get_trip_use_cases] = override_trip_uc
    app.dependency_overrides[get_redis] = override_redis

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        c.queue = queue
        c.redis = redis
        yield c
