import json
from collections.abc import AsyncGenerator, Awaitable, Callable
from datetime import date
from typing import Any
from uuid import UUID, uuid4

import fakeredis.aioredis
import pytest_asyncio
from fastapi import Depends
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.application.use_cases.auth_use_cases import AuthUseCases
from src.application.use_cases.conversation_turn_use_case import SubmitConversationTurnUseCase
from src.application.use_cases.trip_use_cases import TripUseCases
from src.application.use_cases.planning_operation_use_cases import PlanningOperationUseCases
from src.infrastructure.persistence.planning_operations import SQLPlanningOperations
from src.infrastructure.persistence.planning_reads import SQLPlanningReads
from src.domain.entities.trip import Day, TripItem, TripStatus
from src.domain.interfaces.email import EmailSender
from src.domain.interfaces.job_queue import JobQueue
from src.domain.interfaces.status_publisher import StatusPublisher
from src.domain.services.itinerary_planner import ItineraryPlanner
from src.domain.value_objects.date_range import DateRange
from src.domain.value_objects.destination import Destination
from src.domain.value_objects.preferences import TravelPreferences
from src.domain.value_objects.requirement import ParsedRequirement
from src.infrastructure.auth.jwt import JWTTokenService
from src.infrastructure.auth.password import BcryptPasswordHasher
from src.infrastructure.jobs.publisher import RedisStatusPublisher
from src.infrastructure.persistence.conversation_repository import SQLModelConversationRepository
from src.infrastructure.persistence.database import get_session, get_session_factory
from src.infrastructure.persistence.trip_repository import SQLModelTripRepository
from src.infrastructure.persistence.user_repository import SQLModelUserRepository
from src.presentation.app import create_app
from src.presentation.dependencies import (
    get_auth_use_cases,
    get_conversation_turn_use_case,
    get_redis,
    get_rate_limiter,
    get_trip_use_cases,
    get_planning_operation_use_cases,
)


class TestClient(AsyncClient):
    """AsyncClient 扩展：在测试夹具中携带 queue/redis 句柄。

    仅测试代码使用。通过子类化并改写 __aenter__ 的返回类型，
    让 httpx 客户端在类型层拥有 queue/redis 属性，避免动态赋值被类型检查拒绝。
    """

    queue: "FakeJobQueue"
    redis: Any
    email_sender: "FakeEmailSender"
    turn_extractor: "FakeTurnExtractor"

    async def __aenter__(self) -> "TestClient":
        await super().__aenter__()
        return self


class FakePlanner(ItineraryPlanner):
    # 不再设 status（由 use case.complete_generation 翻转）；仅填 days。
    async def generate(self, trip, context=None, *, progress=None):
        trip.days = [
            Day(
                day_number=1,
                items=[TripItem(type="attraction", name="浅草寺", description="东京最古老的寺庙", order=1)],
            )
        ]
        return trip


class FakeJobQueue(JobQueue):
    def __init__(self):
        self.jobs: list = []
        self.completer: Callable[[UUID, UUID, Any], Awaitable[None]] | None = None

    async def enqueue_trip_generation(self, trip_id, user_id, context=None, *, run_id=None):
        self.jobs.append((trip_id, user_id, context, run_id))

    async def flush(self) -> None:
        assert self.completer is not None
        jobs, self.jobs = self.jobs, []
        for trip_id, user_id, context, run_id in jobs:
            await self.completer(trip_id, user_id, context, run_id)


class FakeTurnExtractor:
    def __init__(self):
        self.contexts = []

    async def parse(self, text, history=None, *, context=None):
        assert context is not None
        self.contexts.append(context)
        planning = " ".join([*(m.content for m in context.history if m.role == "user"), text])
        destination = Destination("东京", "日本") if "东京" in planning else None
        date_range = DateRange(date(2026, 10, 1), date(2026, 10, 5)) if "5 天" in planning else None
        return ParsedRequirement(
            destination=destination,
            date_range=date_range,
            preferences=TravelPreferences(budget_level="medium"),
            travelers=["两个人"] if "两个人" in planning else [],
            constraints=["不要迪士尼"] if "迪士尼" in planning else [],
            missing_required=(["destination.city"] if destination is None else []) +
                             (["date_range"] if date_range is None else []),
            action="confirm" if "生成" in text else "revise" if "换" in text else "supplement",
        )


class FakeStatusPublisher(StatusPublisher):
    def __init__(self, redis):
        self.redis = redis

    async def publish(self, trip_id, status, failed: bool = False):
        await self.redis.publish(
            RedisStatusPublisher.channel(trip_id),
            json.dumps(
                {"trip_id": str(trip_id), "status": status.value, "failed": failed}
            ),
        )


class FakeEmailSender(EmailSender):
    def __init__(self):
        self.sent: list[tuple[str, str]] = []

    def send_reset_link(self, email: str, link: str) -> None:
        self.sent.append((email, link))


@pytest_asyncio.fixture
async def client(db_engine, rate_redis) -> AsyncGenerator["TestClient", None]:
    from src.infrastructure.rate_limits import RedisRateLimiter
    keys = [key async for key in rate_redis.scan_iter(match="tripilot:rate:*")]
    if keys:
        await rate_redis.delete(*keys)
    app = create_app()
    app.dependency_overrides[get_rate_limiter] = lambda: RedisRateLimiter(rate_redis)
    factory = async_sessionmaker(db_engine, class_=AsyncSession, expire_on_commit=False)
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    queue = FakeJobQueue()
    publisher = FakeStatusPublisher(redis)
    email_sender = FakeEmailSender()

    turn_extractor = FakeTurnExtractor()

    operations = SQLPlanningOperations(factory)
    planning = PlanningOperationUseCases(operations, SQLPlanningReads(factory), turn_extractor, queue)

    async def complete(trip_id, user_id, context=None, run_id=None):
        assert await operations.claim_run(run_id) == "claimed"
        trip = await SQLPlanningReads(factory).trip(trip_id, user_id)
        trip = await FakePlanner().generate(trip, context)
        trip.status = TripStatus.GENERATED
        assert await operations.finish_run(run_id, trip=trip)
        await publisher.publish(trip_id, trip.status)

    queue.completer = complete

    async def override_get_session():
        async with factory() as session:
            yield session

    def override_auth_uc(session: AsyncSession = Depends(get_session)):
        return AuthUseCases(
            users=SQLModelUserRepository(session),
            password_hasher=BcryptPasswordHasher(),
            token_service=JWTTokenService(secret="test-secret"),
            email_sender=email_sender,
        )

    def override_trip_uc(session: AsyncSession = Depends(get_session)):
        return TripUseCases(
            trips=SQLModelTripRepository(session),
            planner=FakePlanner(),
            queue=queue,
            events=publisher,
            conversations=SQLModelConversationRepository(session),
            planning=planning,
        )

    def override_redis():
        return redis

    def override_turn_uc(session: AsyncSession = Depends(get_session)):
        return SubmitConversationTurnUseCase(
            SQLModelConversationRepository(session), SQLModelTripRepository(session),
            turn_extractor, override_trip_uc(session), planning=planning,
        )

    app.dependency_overrides[get_planning_operation_use_cases] = lambda: planning
    app.dependency_overrides[get_session_factory] = lambda: factory
    app.dependency_overrides[get_session] = override_get_session
    app.dependency_overrides[get_auth_use_cases] = override_auth_uc
    app.dependency_overrides[get_trip_use_cases] = override_trip_uc
    app.dependency_overrides[get_redis] = override_redis
    app.dependency_overrides[get_conversation_turn_use_case] = override_turn_uc

    transport = ASGITransport(app=app)
    async with TestClient(transport=transport, base_url="http://test", headers={"Origin": "http://localhost:3000"}) as c:
        c.queue = queue
        c.redis = redis
        c.email_sender = email_sender
        c.turn_extractor = turn_extractor
        yield c
