from uuid import uuid4

import pytest_asyncio
from fastapi import Depends
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.application.use_cases.auth_use_cases import AuthUseCases
from src.application.use_cases.trip_use_cases import TripUseCases
from src.domain.entities.trip import Day, TripItem, TripStatus
from src.domain.services.itinerary_planner import ItineraryPlanner
from src.infrastructure.auth.jwt import JWTTokenService
from src.infrastructure.auth.password import BcryptPasswordHasher
from src.infrastructure.persistence.database import get_session
from src.infrastructure.persistence.trip_repository import SQLModelTripRepository
from src.infrastructure.persistence.user_repository import SQLModelUserRepository
from src.presentation.app import create_app
from src.presentation.dependencies import (
    get_auth_use_cases,
    get_trip_use_cases,
)


class FakePlanner(ItineraryPlanner):
    async def generate(self, trip):
        trip.days = [
            Day(
                day_number=1,
                items=[TripItem(type="attraction", name="浅草寺", order=1)],
            )
        ]
        trip.status = TripStatus.DRAFT
        return trip


@pytest_asyncio.fixture
async def client(db_engine):
    app = create_app()
    factory = async_sessionmaker(db_engine, class_=AsyncSession, expire_on_commit=False)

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
        return TripUseCases(trips=SQLModelTripRepository(session), planner=FakePlanner())

    app.dependency_overrides[get_session] = override_get_session
    app.dependency_overrides[get_auth_use_cases] = override_auth_uc
    app.dependency_overrides[get_trip_use_cases] = override_trip_uc

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


async def test_full_user_journey(client):
    email = f"traveller-{uuid4().hex[:8]}@example.com"
    password = "password123"

    # 注册 → 登录
    assert (
        await client.post(
            "/api/v1/auth/register",
            json={"email": email, "password": password},
        )
    ).status_code == 201
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
    )
    token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # 创建行程（AI 生成）
    created = await client.post(
        "/api/v1/trips",
        json={
            "destination": {"city": "东京", "country": "日本"},
            "date_range": {"start_date": "2026-09-01", "end_date": "2026-09-05"},
            "preferences": {"interests": ["美食", "历史"], "budget_level": "high"},
        },
        headers=headers,
    )
    assert created.status_code == 201
    trip = created.json()
    assert trip["status"] == "draft"
    assert trip["days"][0]["items"][0]["name"] == "浅草寺"

    # 查看列表 → 详情
    listing = await client.get("/api/v1/trips", headers=headers)
    assert len(listing.json()) == 1
    detail = await client.get(f"/api/v1/trips/{trip['id']}", headers=headers)
    assert detail.json()["destination"]["city"] == "东京"

    # 更新状态 → 删除
    updated = await client.patch(
        f"/api/v1/trips/{trip['id']}",
        json={"status": "confirmed"},
        headers=headers,
    )
    assert updated.json()["status"] == "confirmed"
    deleted = await client.delete(f"/api/v1/trips/{trip['id']}", headers=headers)
    assert deleted.status_code == 204