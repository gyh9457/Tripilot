import pytest_asyncio
from fastapi import Depends
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from uuid import uuid4

from src.application.use_cases.auth_use_cases import AuthUseCases
from src.infrastructure.auth.jwt import JWTTokenService
from src.infrastructure.auth.password import BcryptPasswordHasher
from src.infrastructure.persistence.database import get_session
from src.infrastructure.persistence.user_repository import SQLModelUserRepository
from src.presentation.app import create_app
from src.presentation.dependencies import get_auth_use_cases, get_rate_limiter


class FakeEmailSender:
    def __init__(self):
        self.sent: list[tuple[str, str]] = []

    def send_reset_link(self, email: str, link: str) -> None:
        self.sent.append((email, link))


@pytest_asyncio.fixture
async def client(db_engine, rate_redis):
    from src.infrastructure.rate_limits import RedisRateLimiter
    keys = [key async for key in rate_redis.scan_iter(match="tripilot:rate:*")]
    if keys:
        await rate_redis.delete(*keys)
    app = create_app()
    app.dependency_overrides[get_rate_limiter] = lambda: RedisRateLimiter(rate_redis)
    factory = async_sessionmaker(db_engine, class_=AsyncSession, expire_on_commit=False)
    email_sender = FakeEmailSender()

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

    app.dependency_overrides[get_session] = override_get_session
    app.dependency_overrides[get_auth_use_cases] = override_auth_uc

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test", headers={"Origin": "http://localhost:3000"}) as c:
        c.email_sender = email_sender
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


async def test_forgot_password_returns_200_for_any_email(client):
    # 未注册邮箱同样返回 200（防枚举），且不发送链接。
    resp = await client.post(
        "/api/v1/auth/forgot-password",
        json={"email": "ghost@example.com"},
    )
    assert resp.status_code == 200
    assert "重置链接已发送" in resp.json()["message"]
    assert client.email_sender.sent == []


async def test_forgot_password_sends_link_for_registered_user(client):
    await client.post(
        "/api/v1/auth/register",
        json={"email": "erin@example.com", "password": "password123"},
    )
    resp = await client.post(
        "/api/v1/auth/forgot-password",
        json={"email": "erin@example.com"},
    )
    assert resp.status_code == 200
    assert len(client.email_sender.sent) == 1
    assert client.email_sender.sent[0][0] == "erin@example.com"


async def test_reset_password_with_valid_token_and_revokes_old_session(client):
    await client.post(
        "/api/v1/auth/register",
        json={"email": "frank@example.com", "password": "password123"},
    )
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "frank@example.com", "password": "password123"},
    )
    old_refresh = login.cookies["refresh_token"]

    await client.post(
        "/api/v1/auth/forgot-password",
        json={"email": "frank@example.com"},
    )
    from urllib.parse import parse_qs, urlparse

    link = client.email_sender.sent[0][1]
    token = parse_qs(urlparse(link).query)["token"][0]

    resp = await client.post(
        "/api/v1/auth/reset-password",
        json={"token": token, "password": "newpassword123"},
    )
    assert resp.status_code == 200

    # 新密码可登录。
    assert (
        await client.post(
            "/api/v1/auth/login",
            json={"email": "frank@example.com", "password": "newpassword123"},
        )
    ).status_code == 200
    # 旧 refresh 被吊销（token_version 自增）。
    assert (
        await client.post(
            "/api/v1/auth/refresh",
            cookies={"refresh_token": old_refresh},
        )
    ).status_code == 401


async def test_reset_password_with_bad_token_returns_400(client):
    from src.infrastructure.auth.jwt import JWTTokenService

    # access token 当作 reset token 提交：type 不符 → 400「链接无效」。
    bad_token = JWTTokenService(secret="test-secret").create_access_token(uuid4(), token_version=0)
    resp = await client.post(
        "/api/v1/auth/reset-password",
        json={"token": bad_token, "password": "newpassword123"},
    )
    assert resp.status_code == 400
    assert resp.json()["error"] == "reset_token_invalid"
    assert resp.json()["message"] == "链接无效"


async def test_reset_password_with_expired_token_returns_400(client):
    from src.infrastructure.auth.jwt import JWTTokenService

    expired = JWTTokenService(secret="test-secret").create_password_reset_token(
        uuid4(), minutes=-1
    )
    resp = await client.post(
        "/api/v1/auth/reset-password",
        json={"token": expired, "password": "newpassword123"},
    )
    assert resp.status_code == 400
    assert resp.json()["error"] == "reset_token_invalid"
    assert resp.json()["message"] == "链接已过期"