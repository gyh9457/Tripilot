from datetime import date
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
    get_current_user,
    get_trip_use_cases,
)


class FakePlanner(ItineraryPlanner):
    async def generate(self, trip):
        trip.days = [
            Day(
                day_number=1,
                items=[
                    TripItem(
                        type="attraction",
                        name="浅草寺",
                        description="东京最古老的寺庙",
                        order=1,
                    )
                ],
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
        return TripUseCases(
            trips=SQLModelTripRepository(session),
            planner=FakePlanner(),
        )

    app.dependency_overrides[get_session] = override_get_session
    app.dependency_overrides[get_auth_use_cases] = override_auth_uc
    app.dependency_overrides[get_trip_use_cases] = override_trip_uc

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


async def _register_and_token(client) -> str:
    email = f"user-{uuid4().hex[:8]}@example.com"
    await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "password123"},
    )
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "password123"},
    )
    return login.json()["access_token"]


def _create_payload() -> dict:
    return {
        "destination": {"city": "东京", "country": "日本"},
        "date_range": {"start_date": "2026-09-01", "end_date": "2026-09-05"},
        "preferences": {"interests": ["美食"], "budget_level": "medium", "pace": "moderate"},
    }


async def test_create_and_get_trip(client):
    token = await _register_and_token(client)
    headers = {"Authorization": f"Bearer {token}"}

    resp = await client.post("/api/v1/trips", json=_create_payload(), headers=headers)
    assert resp.status_code == 201
    body = resp.json()
    assert body["status"] == "draft"
    assert body["destination"]["city"] == "东京"
    assert len(body["days"]) == 1
    assert body["days"][0]["items"][0]["name"] == "浅草寺"

    trip_id = body["id"]
    resp = await client.get(f"/api/v1/trips/{trip_id}", headers=headers)
    assert resp.status_code == 200
    assert resp.json()["id"] == trip_id


async def test_list_trips(client):
    token = await _register_and_token(client)
    headers = {"Authorization": f"Bearer {token}"}
    await client.post("/api/v1/trips", json=_create_payload(), headers=headers)
    await client.post("/api/v1/trips", json=_create_payload(), headers=headers)

    resp = await client.get("/api/v1/trips", headers=headers)
    assert resp.status_code == 200
    assert len(resp.json()) == 2


async def test_update_trip_status(client):
    token = await _register_and_token(client)
    headers = {"Authorization": f"Bearer {token}"}
    created = await client.post("/api/v1/trips", json=_create_payload(), headers=headers)
    trip_id = created.json()["id"]

    resp = await client.patch(
        f"/api/v1/trips/{trip_id}",
        json={"status": "confirmed"},
        headers=headers,
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "confirmed"


async def test_delete_trip(client):
    token = await _register_and_token(client)
    headers = {"Authorization": f"Bearer {token}"}
    created = await client.post("/api/v1/trips", json=_create_payload(), headers=headers)
    trip_id = created.json()["id"]

    resp = await client.delete(f"/api/v1/trips/{trip_id}", headers=headers)
    assert resp.status_code == 204
    resp = await client.get(f"/api/v1/trips/{trip_id}", headers=headers)
    assert resp.status_code == 404


async def test_trip_requires_auth(client):
    resp = await client.post("/api/v1/trips", json=_create_payload())
    assert resp.status_code == 401


async def test_other_user_cannot_read_trip(client):
    token_a = await _register_and_token(client)
    created = await client.post(
        "/api/v1/trips", json=_create_payload(),
        headers={"Authorization": f"Bearer {token_a}"},
    )
    trip_id = created.json()["id"]

    token_b = await _register_and_token(client)
    resp = await client.get(
        f"/api/v1/trips/{trip_id}",
        headers={"Authorization": f"Bearer {token_b}"},
    )
    assert resp.status_code == 404


async def test_patch_invalid_status_returns_422(client):
    token = await _register_and_token(client)
    headers = {"Authorization": f"Bearer {token}"}
    created = await client.post("/api/v1/trips", json=_create_payload(), headers=headers)
    trip_id = created.json()["id"]
    resp = await client.patch(
        f"/api/v1/trips/{trip_id}",
        json={"status": "bogus"},
        headers=headers,
    )
    assert resp.status_code == 422