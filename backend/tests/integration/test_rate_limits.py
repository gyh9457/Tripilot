import asyncio
from uuid import uuid4

import pytest

from src.domain.exceptions import RateLimitExceededError
from src.infrastructure.rate_limits import RedisRateLimiter, rate_key


async def test_real_redis_atomic_last_slot_and_ttl(rate_redis):
    limiter = RedisRateLimiter(rate_redis)
    key = rate_key("integration", str(uuid4()))

    async def check():
        try:
            await limiter.check([(key, 5)])
            return True
        except RateLimitExceededError as error:
            assert 1 <= error.retry_after <= 60
            return False

    results = await asyncio.gather(*(check() for _ in range(25)))
    assert sum(results) == 5
    assert int(await rate_redis.get(key)) == 25
    assert 1 <= await rate_redis.ttl(key) <= 60
    await rate_redis.delete(key)


async def test_real_redis_counts_all_scopes_on_rejected_attempt(rate_redis):
    limiter = RedisRateLimiter(rate_redis)
    keys = [rate_key("integration", str(uuid4())) for _ in range(2)]
    await limiter.check([(keys[0], 1), (keys[1], 5)])
    with pytest.raises(RateLimitExceededError):
        await limiter.check([(keys[0], 1), (keys[1], 5)])
    assert [int(await rate_redis.get(key)) for key in keys] == [2, 2]
    await rate_redis.delete(*keys)


async def test_http_login_limit_counts_failures_and_ignores_forwarded_ip(rate_redis):
    from httpx import ASGITransport, AsyncClient

    from src.domain.exceptions import InvalidCredentialsError
    from src.presentation.app import create_app
    from src.presentation.dependencies import get_auth_use_cases, get_rate_limiter

    ip = str(uuid4())
    email = "rate-" + str(uuid4()) + "@example.com"
    called = []

    class Auth:
        async def login(self, *args):
            called.append(args)
            raise InvalidCredentialsError("invalid credentials")

    app = create_app()
    app.dependency_overrides[get_auth_use_cases] = lambda: Auth()
    app.dependency_overrides[get_rate_limiter] = lambda: RedisRateLimiter(rate_redis)
    async with AsyncClient(
        transport=ASGITransport(app=app, client=(ip, 1)),
        base_url="http://test",
        headers={"Origin": "http://localhost:3000"},
    ) as client:
        for index in range(5):
            response = await client.post(
                "/api/v1/auth/login",
                json={"email": email, "password": "bad"},
                headers={"X-Forwarded-For": f"192.0.2.{index}"},
            )
            assert response.status_code == 401
        response = await client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": "bad"},
            headers={"X-Forwarded-For": "192.0.2.99"},
        )
        assert response.status_code == 429
        assert response.json()["error"] == "rate_limit_exceeded"
        assert 1 <= int(response.headers["retry-after"]) <= 60
        assert response.headers["access-control-allow-origin"] == "http://localhost:3000"
    assert len(called) == 5
    await rate_redis.delete(rate_key("login-ip", ip), rate_key("login-email-ip", email + "|" + ip))


async def test_expiring_window_still_rejects_over_limit(rate_redis):
    key = rate_key("integration", str(uuid4()))
    await rate_redis.set(key, 5, px=500)
    with pytest.raises(RateLimitExceededError) as caught:
        await RedisRateLimiter(rate_redis).check([(key, 5)])
    assert caught.value.retry_after == 1
    await rate_redis.delete(key)


async def test_http_real_redis_connection_failure_is_closed():
    import redis.asyncio as redis
    from httpx import ASGITransport, AsyncClient
    from redis.asyncio.retry import Retry
    from redis.backoff import NoBackoff

    from src.presentation.app import create_app
    from src.presentation.dependencies import get_auth_use_cases, get_rate_limiter

    connection = redis.from_url("redis://127.0.0.1:9/15", retry=Retry(NoBackoff(), 0))
    app = create_app()
    # Any business access is a failure: the limiter must reject first.
    app.dependency_overrides[get_auth_use_cases] = lambda: None
    app.dependency_overrides[get_rate_limiter] = lambda: RedisRateLimiter(connection)
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post(
                "/api/v1/auth/login",
                headers={"Origin": "http://localhost:3000"},
                json={"email": "a@example.com", "password": "bad"},
            )
        assert response.status_code == 503
        assert response.json()["error"] == "rate_limit_unavailable"
        assert "127.0.0.1" not in response.text
    finally:
        await connection.aclose()


@pytest.mark.parametrize("scope,limit", [("login-ip", 20), ("paid-user", 15), ("paid-ip", 60)])
async def test_http_configured_rate_limits(rate_redis, scope, limit):
    from fastapi import Request
    from httpx import ASGITransport, AsyncClient

    from src.domain.entities.user import User
    from src.domain.exceptions import InvalidCredentialsError
    from src.domain.value_objects.requirement import ParsedRequirement
    from src.presentation.app import create_app
    from src.presentation.dependencies import (
        get_auth_use_cases,
        get_current_user,
        get_rate_limiter,
        get_requirement_use_cases,
    )

    ip = str(uuid4())
    user = User(email="a@example.com", hashed_password="unused")
    called = []

    class Business:
        async def parse(self, text, *, user_id=None, operation_id=None):
            called.append(text)
            from src.domain.value_objects.preferences import TravelPreferences

            return ParsedRequirement(
                destination=None, date_range=None, preferences=TravelPreferences()
            )

        async def login(self, *args):
            called.append(args)
            raise InvalidCredentialsError("invalid credentials")

    def current_user(request: Request):
        if scope == "paid-ip":
            return User(email="a@example.com", hashed_password="unused")
        return user

    app = create_app()
    app.dependency_overrides[get_current_user] = current_user
    app.dependency_overrides[get_auth_use_cases] = lambda: Business()
    app.dependency_overrides[get_requirement_use_cases] = lambda: Business()
    app.dependency_overrides[get_rate_limiter] = lambda: RedisRateLimiter(rate_redis)
    async with AsyncClient(
        transport=ASGITransport(app=app, client=(ip, 1)),
        base_url="http://test",
        headers={"Origin": "http://localhost:3000"},
    ) as client:
        for index in range(limit + 1):
            path = "/api/v1/auth/login" if scope == "login-ip" else "/api/v1/trips/parse"
            body = (
                {"email": str(uuid4()) + "@example.com", "password": "bad"}
                if scope == "login-ip"
                else {"text": "Tokyo"}
            )
            response = await client.post(path, json=body, headers={"Idempotency-Key": str(uuid4())})
            if index < limit:
                assert response.status_code == (401 if scope == "login-ip" else 200)
            else:
                assert response.status_code == 429
                assert int(response.headers["retry-after"]) >= 1
    assert len(called) == limit
