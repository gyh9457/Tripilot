import os

# Set these before application imports; never inherit real service credentials.
os.environ.update({
    "LLM_API_KEY": "test-only",
    "LLM_BASE_URL": "http://127.0.0.1:9/v1",
    "LLM_MODEL": "gpt-4o-mini",
    "AMAP_MCP_KEY": "",
    "JWT_SECRET": "test-secret",
    "COOKIE_SECURE": "false",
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
        await conn.run_sync(SQLModel.metadata.create_all)
    yield engine
    async with engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.drop_all)
    await engine.dispose()
