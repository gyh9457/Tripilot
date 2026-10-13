import pytest
from fastapi.testclient import TestClient

from src.presentation.app import create_app
from src.presentation.dependencies import get_auth_use_cases, get_redis


class UnavailableRedis:
    async def eval(self, *args):
        from redis.exceptions import ConnectionError

        raise ConnectionError("private redis detail")


def test_login_rate_service_failure_is_closed():
    app = create_app()

    class Auth:
        async def login(self, *args):
            from src.domain.exceptions import InvalidCredentialsError

            raise InvalidCredentialsError("invalid credentials")

    app.dependency_overrides[get_auth_use_cases] = lambda: Auth()
    app.dependency_overrides[get_redis] = lambda: UnavailableRedis()
    response = TestClient(app).post(
        "/api/v1/auth/login",
        headers={"Origin": "http://localhost:3000"},
        json={"email": "a@example.com", "password": "whatever"},
    )
    assert response.status_code == 503
    assert response.json()["error"] == "rate_limit_unavailable"
    assert "private redis detail" not in response.text


@pytest.mark.parametrize(
    "path,body",
    [
        ("/api/v1/trips/parse", {"text": "Tokyo"}),
        (
            "/api/v1/trips",
            {
                "destination": {"city": "Tokyo", "country": "Japan"},
                "date_range": {"start_date": "2026-01-01", "end_date": "2026-01-02"},
                "conversation_id": "00000000-0000-0000-0000-000000000001",
            },
        ),
        (
            "/api/v1/conversations/00000000-0000-0000-0000-000000000001/turns",
            {"message_id": "00000000-0000-0000-0000-000000000002", "text": "Tokyo"},
        ),
        ("/api/v1/conversations/00000000-0000-0000-0000-000000000001/generation/retry", None),
    ],
)
def test_paid_routes_fail_closed_before_business(path, body):
    from src.domain.entities.user import User
    from src.presentation.dependencies import (
        get_conversation_turn_use_case,
        get_current_user,
        get_requirement_use_cases,
        get_trip_use_cases,
    )

    app = create_app()
    app.dependency_overrides[get_current_user] = lambda: User(
        email="a@example.com", hashed_password="unused"
    )
    app.dependency_overrides[get_redis] = lambda: UnavailableRedis()
    for dependency in [
        get_trip_use_cases,
        get_requirement_use_cases,
        get_conversation_turn_use_case,
    ]:
        app.dependency_overrides[dependency] = lambda: None
    response = TestClient(app).post(path, headers={"Origin": "http://localhost:3000"}, json=body)
    assert response.status_code == 503
    assert response.json()["error"] == "rate_limit_unavailable"
