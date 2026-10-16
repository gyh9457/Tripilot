from types import SimpleNamespace
from uuid import uuid4
from unittest.mock import AsyncMock
import pytest
from fastapi import FastAPI
from httpx import AsyncClient, ASGITransport
from src.presentation.routes import trips, conversations
from src.presentation.dependencies import get_current_user, get_planning_activity_use_cases


@pytest.mark.asyncio
async def test_activity_routes_validate_paging_and_forward_owner():
    app = FastAPI()
    app.include_router(trips.router)
    app.include_router(conversations.router)
    owner = uuid4()
    conv = uuid4()
    trip = uuid4()
    run = uuid4()
    use_cases = SimpleNamespace(
        runs=AsyncMock(return_value={"items": [], "next_cursor": None}),
        activities=AsyncMock(
            return_value={
                "items": [],
                "next_seq": 0,
                "has_more": False,
                "run_state": "running",
                "history_availability": "partial",
            }
        ),
    )
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=owner)
    app.dependency_overrides[get_planning_activity_use_cases] = lambda: use_cases
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        assert (await client.get(f"/conversations/{conv}/planning-runs")).json() == {
            "items": [],
            "next_cursor": None,
        }
        assert (await client.get(f"/trips/{trip}/runs/{run}/activities")).status_code == 200
        for path in (
            f"/conversations/{conv}/planning-runs?limit=101",
            f"/trips/{trip}/runs/{run}/activities?after_seq=-1",
            f"/trips/{trip}/runs/{run}/activities?limit=201",
        ):
            assert (await client.get(path)).status_code == 422
    use_cases.runs.assert_awaited_once_with(conv, owner, before=None, limit=20)
    use_cases.activities.assert_awaited_once_with(trip, run, owner, after_seq=0, limit=100)
