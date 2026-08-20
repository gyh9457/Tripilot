import pytest_asyncio
from fastapi import Depends
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.application.use_cases.auth_use_cases import AuthUseCases
from src.infrastructure.auth.jwt import JWTTokenService
from src.infrastructure.auth.password import BcryptPasswordHasher
from src.infrastructure.persistence.database import get_session
from src.infrastructure.persistence.user_repository import SQLModelUserRepository
from src.presentation.app import create_app
from src.presentation.dependencies import get_auth_use_cases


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

    app.dependency_overrides[get_session] = override_get_session
    app.dependency_overrides[get_auth_use_cases] = override_auth_uc

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


async def test_register_and_login_flow(client):
    resp = await client.post(
        "/api/v1/auth/register",
        json={"email": "alice@example.com", "password": "password123", "display_name": "Alice"},
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["email"] == "alice@example.com"
    assert data["display_name"] == "Alice"
    # 验证 cookie 被设置
    assert "access_token" in resp.cookies
    assert "refresh_token" in resp.cookies

    resp = await client.post(
        "/api/v1/auth/login",
        json={"email": "alice@example.com", "password": "password123"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["email"] == "alice@example.com"
    assert "access_token" in resp.cookies


async def test_login_wrong_password_returns_401(client):
    await client.post(
        "/api/v1/auth/register",
        json={"email": "bob@example.com", "password": "password123"},
    )
    resp = await client.post(
        "/api/v1/auth/login",
        json={"email": "bob@example.com", "password": "wrongpass"},
    )
    assert resp.status_code == 401
    assert resp.json()["error"] == "invalid_credentials"


async def test_duplicate_email_register_returns_409(client):
    payload = {"email": "carol@example.com", "password": "password123"}
    assert (await client.post("/api/v1/auth/register", json=payload)).status_code == 201
    resp = await client.post("/api/v1/auth/register", json=payload)
    assert resp.status_code == 409
    assert resp.json()["error"] == "email_already_registered"


async def test_refresh_returns_new_access(client):
    await client.post(
        "/api/v1/auth/register",
        json={"email": "dave@example.com", "password": "password123"},
    )
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "dave@example.com", "password": "password123"},
    )
    # 使用 login 设置的 cookie 调 refresh
    resp = await client.post(
        "/api/v1/auth/refresh",
        cookies={"refresh_token": login.cookies["refresh_token"]},
    )
    assert resp.status_code == 200
    assert resp.json()["email"] == "dave@example.com"