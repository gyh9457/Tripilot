import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from src.presentation.app import create_app


@pytest_asyncio.fixture
async def client():
    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


async def test_health_check(client):
    resp = await client.get("/api/v1/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


async def test_unknown_route_returns_404(client):
    resp = await client.get("/api/v1/nope")
    assert resp.status_code == 404