from datetime import date

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from src.infrastructure.config import Settings
from src.presentation.app import create_app
from src.presentation.schemas.conversations import MessageCreate
from src.presentation.schemas.trips import DateRangeIn, ParseRequirementRequest, PreferencesIn


def test_production_configuration_rejects_and_hides_secrets():
    with pytest.raises(ValidationError) as caught:
        Settings.model_validate(
            {"app_env": "production", "jwt_secret": "private-short", "llm_api_key": "private-key"}
        )
    assert "private-short" not in str(caught.value)
    assert "private-key" not in str(caught.value)


@pytest.mark.parametrize(
    "origin",
    [
        None,
        "null",
        "https://evil.test",
        "http://localhost:3000/path",
        "http://u@localhost:3000",
        "http://localhost:3000?x=1",
    ],
)
def test_untrusted_origin_rejected_before_business(origin):
    headers = {"Origin": origin} if origin else {}
    response = TestClient(create_app()).post("/api/v1/auth/logout", headers=headers)
    assert response.status_code == 403
    assert response.json()["error"] == "untrusted_origin"


def test_duplicate_origin_rejected():
    response = TestClient(create_app()).post(
        "/api/v1/auth/logout",
        headers=[("Origin", "http://localhost:3000"), ("Origin", "http://localhost:3000")],
    )
    assert response.status_code == 403


def test_body_limit_rejects_with_cors():
    response = TestClient(create_app()).post(
        "/api/v1/auth/login", headers={"Origin": "http://localhost:3000"}, content=b"x" * 65537
    )
    assert response.status_code == 413
    assert response.json()["error"] == "request_body_too_large"
    assert response.headers["access-control-allow-origin"] == "http://localhost:3000"


@pytest.mark.parametrize(
    "model,kwargs",
    [
        (ParseRequirementRequest, {"text": " "}),
        (ParseRequirementRequest, {"text": "x" * 4001}),
        (MessageCreate, {"role": "user", "content": "x" * 4001}),
        (PreferencesIn, {"interests": ["x"] * 51}),
        (PreferencesIn, {"interests": ["x" * 2001]}),
        (DateRangeIn, {"start_date": date(2026, 1, 1), "end_date": date(2026, 1, 31)}),
    ],
)
def test_fields_are_bounded(model, kwargs):
    with pytest.raises(ValidationError):
        model(**kwargs)


@pytest.mark.parametrize(
    "origin",
    [
        "https://*.example.com",
        "https://bad_host.test",
        "https://host.test:bad",
        "https://host.test#",
        "https://host.test?",
        "https://host.test:",
    ],
)
def test_production_rejects_invalid_origins_without_secret_values(origin):
    with pytest.raises(ValidationError) as caught:
        Settings.model_validate(
            {
                "app_env": "production",
                "cookie_secure": True,
                "jwt_secret": "s" * 32,
                "registration_enabled": False,
                "cors_origins": origin,
                "frontend_url": "https://host.test",
                "llm_base_url": "https://model.test/v1",
                "llm_api_key": "private-api-key",
            }
        )
    assert "private-api-key" not in str(caught.value)
    assert "CORS_ORIGINS" in str(caught.value)


@pytest.mark.asyncio
@pytest.mark.parametrize("content_length", [None, b"1"])
async def test_streaming_body_is_rejected_before_business_even_with_false_length(content_length):
    from src.presentation.access_boundary import AccessBoundaryMiddleware

    called = []
    sent = []
    messages = iter(
        [
            {"type": "http.request", "body": b"a" * 32768, "more_body": True},
            {"type": "http.request", "body": b"a" * 32769, "more_body": False},
        ]
    )

    async def receive():
        return next(messages)

    async def send(message):
        sent.append(message)

    async def business(*args):
        called.append(True)

    boundary = AccessBoundaryMiddleware(
        business, origins=["http://localhost:3000"], max_bytes=65536
    )
    await boundary(
        {
            "type": "http",
            "path": "/api/v1/auth/login",
            "method": "POST",
            "headers": [(b"origin", b"http://localhost:3000")]
            + ([(b"content-length", content_length)] if content_length is not None else []),
        },
        receive,
        send,
    )
    assert not called
    assert sent[0]["status"] == 413


@pytest.mark.parametrize("field", ["password", "display_name"])
def test_register_fields_are_bounded(field):
    from src.presentation.schemas.auth import RegisterRequest

    payload = {"email": "a@example.com", "password": "password123"}
    payload[field] = "x" * 4001
    with pytest.raises(ValidationError):
        RegisterRequest(**payload)


def test_preflight_and_trusted_anonymous_write():
    client = TestClient(create_app())
    response = client.options(
        "/api/v1/auth/login",
        headers={"Origin": "http://localhost:3000", "Access-Control-Request-Method": "POST"},
    )
    assert response.status_code == 200
    response = client.post(
        "/api/v1/trips/parse", headers={"Origin": "http://localhost:3000"}, json={"text": "Tokyo"}
    )
    assert response.status_code == 401


@pytest.mark.parametrize(
    "field",
    [
        "request_body_max_bytes",
        "login_ip_per_minute",
        "login_email_ip_per_minute",
        "paid_user_per_minute",
        "paid_ip_per_minute",
        "model_user_daily_limit",
        "model_global_daily_limit",
    ],
)
def test_zero_cannot_disable_limits(field):
    with pytest.raises(ValidationError):
        Settings.model_validate({field: 0})


def test_safe_production_configuration_and_local_test_configuration():
    safe = Settings.model_validate(
        {
            "app_env": "production",
            "database_url": "postgresql+asyncpg://user:synthetic@db/tripilot",
            "redis_url": "redis://redis:6379/0",
            "cookie_secure": True,
            "jwt_secret": "a" * 32,
            "registration_enabled": False,
            "cors_origins": "https://frontend.test",
            "frontend_url": "https://frontend.test/path",
            "llm_base_url": "https://model.test/v1",
        }
    )
    assert safe.app_env == "production"
    assert (
        Settings.model_validate(
            {"app_env": "test", "llm_base_url": "http://localhost:9000"}
        ).app_env
        == "test"
    )


@pytest.mark.parametrize("module", ["src.main", "src.infrastructure.jobs.worker"])
def test_api_and_worker_startup_reject_production_and_hide_values(module):
    import os
    import subprocess
    import sys

    environment = dict(
        os.environ,
        APP_ENV="production",
        JWT_SECRET="startup-private-secret",
        LLM_API_KEY="startup-private-api-key",
        COOKIE_SECURE="false",
    )
    result = subprocess.run(
        [sys.executable, "-c", f"import {module}"],
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert "COOKIE_SECURE" in result.stderr
    assert "JWT_SECRET" in result.stderr
    assert "startup-private-secret" not in result.stderr
    assert "startup-private-api-key" not in result.stderr


def test_production_rejects_blank_secret_even_when_long():
    with pytest.raises(ValidationError, match="JWT_SECRET"):
        Settings.model_validate(
            {
                "app_env": "production",
                "cookie_secure": True,
                "jwt_secret": " " * 32,
                "registration_enabled": False,
                "cors_origins": "https://frontend.test",
                "frontend_url": "https://frontend.test",
                "llm_base_url": "https://model.test/v1",
            }
        )


def test_historical_trip_reads_allow_values_that_new_writes_reject():
    from src.domain.entities.trip import Day, Trip, TripItem
    from src.domain.entities.user import User
    from src.domain.value_objects.date_range import DateRange
    from src.domain.value_objects.destination import Destination
    from src.presentation.dependencies import get_current_user, get_trip_use_cases
    from src.presentation.schemas.trips import UpdateTripRequest

    user = User(email="a@example.com", hashed_password="unused")
    trip = Trip(
        user_id=user.id,
        destination=Destination("Tokyo", "Japan"),
        date_range=DateRange(date(2026, 1, 1), date(2026, 2, 10)),
    )
    trip.days = [
        Day(
            day_number=1,
            items=[
                TripItem(type="attraction", name="old", description="x" * 2001) for _ in range(51)
            ],
        )
    ]

    class Trips:
        async def get_trip(self, *args):
            return trip

    app = create_app()
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_trip_use_cases] = lambda: Trips()
    response = TestClient(app).get(f"/api/v1/trips/{trip.id}")
    assert response.status_code == 200
    assert len(response.json()["days"][0]["items"]) == 51
    assert len(response.json()["days"][0]["items"][0]["description"]) == 2001
    with pytest.raises(ValidationError):
        UpdateTripRequest(days=response.json()["days"])


@pytest.mark.asyncio
async def test_exact_body_byte_boundary_reaches_business():
    from fastapi.responses import JSONResponse

    from src.presentation.access_boundary import AccessBoundaryMiddleware

    called = []
    sent = []

    async def receive():
        return {"type": "http.request", "body": b"x" * 65536, "more_body": False}

    async def send(message):
        sent.append(message)

    async def business(scope, receive, send):
        body = await receive()
        called.append(len(body["body"]))
        await JSONResponse({"ok": True})(scope, receive, send)

    boundary = AccessBoundaryMiddleware(
        business, origins=["http://localhost:3000"], max_bytes=65536
    )
    await boundary(
        {
            "type": "http",
            "path": "/api/v1/test",
            "method": "POST",
            "headers": [(b"origin", b"http://localhost:3000")],
        },
        receive,
        send,
    )
    assert called == [65536]
    assert sent[0]["status"] == 200


@pytest.mark.parametrize(
    "location",
    [
        {"address": "x" * 4001},
        {"aliases": ["x"] * 51},
        {"custom": {"address": "x" * 4001}},
        {"custom": [{"aliases": ["x"] * 51}]},
    ],
)
def test_location_limits_reject_writes_and_preserve_historical_reads(location):
    from src.domain.entities.trip import Day, Trip, TripItem
    from src.domain.entities.user import User
    from src.domain.value_objects.date_range import DateRange
    from src.domain.value_objects.destination import Destination
    from src.presentation.dependencies import get_current_user, get_trip_use_cases

    user = User(email="a@example.com", hashed_password="unused")
    trip = Trip(
        user_id=user.id,
        destination=Destination("Tokyo", "Japan"),
        date_range=DateRange(date(2026, 1, 1), date(2026, 1, 2)),
    )
    trip.days = [
        Day(day_number=1, items=[TripItem(type="attraction", name="old", location=location)])
    ]
    original_days = trip.days
    writes = []

    class Trips:
        async def get_trip(self, *args):
            return trip

        async def update_trip(self, value):
            writes.append(value)
            return value

    app = create_app()
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_trip_use_cases] = lambda: Trips()
    client = TestClient(app)
    read = client.get(f"/api/v1/trips/{trip.id}")
    assert read.status_code == 200
    assert read.json()["days"][0]["items"][0]["location"] == location
    write = client.patch(
        f"/api/v1/trips/{trip.id}",
        headers={"Origin": "http://localhost:3000"},
        json={"days": read.json()["days"]},
    )
    assert write.status_code == 422
    assert writes == []
    assert trip.days is original_days


def test_location_bounds_keep_arbitrary_nested_shapes_at_the_boundary():
    from uuid import uuid4

    from src.presentation.schemas.trips import TripItemIn

    location = {
        "latitude": 1.5,
        "custom": {"address": "x" * 4000, "aliases": ["x"] * 50, "available": True},
    }
    item = TripItemIn(id=str(uuid4()), type="attraction", name="bounded", location=location)
    assert item.location == location
