import os

# Set these before application imports; never inherit real service credentials.
os.environ.update({
    "APP_ENV": "test",
    "CORS_ORIGINS": "http://localhost:3000",
    "LLM_API_KEY": "test-only",
    "LLM_BASE_URL": "http://127.0.0.1:9/v1",
    "LLM_MODEL": "gpt-4o-mini",
    "AMAP_MCP_KEY": "",
    "KNOWLEDGE_ENABLED": "false",
    "EMBEDDING_API_KEY": "",
    "EMBEDDING_BASE_URL": "",
    "JWT_SECRET": "test-secret",
    "COOKIE_SECURE": "false",
    "REGISTRATION_ENABLED": "true",
    "FRONTEND_URL": "https://localhost:3000",
    "OTEL_ENABLED": "false",
    "OTEL_METRICS_ENABLED": "false",
    "LITELLM_LOCAL_MODEL_COST_MAP": "True",
})

# 必须在导入 src.infrastructure.persistence.database 之前设置测试库连接
os.environ["DATABASE_URL"] = os.getenv(
    "DATABASE_URL_TEST",
    "postgresql+asyncpg://tripilot:tripilot@localhost:5432/tripilot_test",
)

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlmodel import SQLModel

import src.infrastructure.persistence.models  # noqa: F401  注册 SQLModel 表


@pytest.fixture(autouse=True)
def external_call_guard(monkeypatch):
    from src.infrastructure.llm import client, mcp_bridge

    attempts = []

    async def block_completion(*args, **kwargs):
        attempts.append("LLM")
        raise RuntimeError("Unexpected external call: LLM; provide a fake response")

    def block_transport(*args, **kwargs):
        attempts.append("MCP")
        raise RuntimeError("Unexpected external call: MCP; provide a fake transport")

    from src.infrastructure.knowledge import embedding

    monkeypatch.setattr(embedding, "aembedding", block_completion)
    monkeypatch.setattr(client, "acompletion", block_completion)
    monkeypatch.setattr(mcp_bridge, "streamable_http_client", block_transport)
    yield
    # A caught exception (e.g. MCP fallback) must not hide an attempted real call.
    if attempts:
        pytest.fail(f"Unexpected external calls: {', '.join(attempts)}; provide test fakes")


@pytest_asyncio.fixture
async def db_engine():
    engine = create_async_engine(os.environ["DATABASE_URL"])
    async with engine.begin() as conn:
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        await conn.run_sync(SQLModel.metadata.create_all)
    yield engine
    async with engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.drop_all)
    await engine.dispose()


@pytest_asyncio.fixture
async def rate_redis():
    """Use only an explicitly named loopback Redis test database (never application data)."""
    from urllib.parse import urlsplit
    import redis.asyncio as redis

    url = os.environ.get("REDIS_URL_TEST")
    if not url:
        pytest.fail("REDIS_URL_TEST must name a dedicated loopback Redis test database")
    parsed = urlsplit(url)
    if parsed.hostname not in {"localhost", "127.0.0.1", "::1"} or parsed.path != "/15":
        pytest.fail("REDIS_URL_TEST must use loopback and dedicated database 15")
    connection = redis.from_url(url, decode_responses=True)
    await connection.ping()
    yield connection
    await connection.aclose()
