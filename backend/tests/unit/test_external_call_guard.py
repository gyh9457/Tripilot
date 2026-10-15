from pathlib import Path

import pytest

pytest_plugins = ["pytester"]


@pytest.fixture
def guarded_run(pytester):
    backend = Path(__file__).resolve().parents[2]
    # A tripwire keeps the failing (pre-guard) test from making a real request.
    pytester.makeconftest(
        f"import sys\nsys.path.insert(0, {str(backend)!r})\n"
        + (backend / "tests/conftest.py").read_text()
        + """
from src.infrastructure.llm import client, mcp_bridge

async def tripwire_completion(*args, **kwargs):
    raise RuntimeError("network tripwire reached")

def tripwire_transport(*args, **kwargs):
    raise RuntimeError("network tripwire reached")

client.acompletion = tripwire_completion
mcp_bridge.streamable_http_client = tripwire_transport
from contextlib import asynccontextmanager
@asynccontextmanager
async def capacity_fake(kind):
    yield
client.external_permit = capacity_fake
mcp_bridge.external_permit = capacity_fake
"""
    )
    pytester.makeini("[pytest]\nasyncio_mode = auto\n")

    def run(source):
        pytester.makepyfile(source)
        return pytester.runpytest_subprocess("-q", timeout=30)

    return run


def test_missing_model_fake_fails_before_transport(guarded_run):
    result = guarded_run("""
from src.infrastructure.llm import client

async def test_missing_fake():
    await client.acompletion(model="test")
""")
    result.assert_outcomes(failed=1, errors=1)
    result.stdout.fnmatch_lines(["*Unexpected external call: LLM*"])


def test_caught_model_error_still_fails_teardown(guarded_run):
    result = guarded_run("""
from src.infrastructure.llm import client

async def test_caught_error():
    try:
        await client.acompletion(model="test")
    except RuntimeError:
        pass
""")
    result.assert_outcomes(passed=1, errors=1)
    result.stdout.fnmatch_lines(["*Unexpected external calls: LLM*"])


def test_mcp_fallback_does_not_hide_missing_fake(guarded_run):
    result = guarded_run("""
from src.infrastructure.llm.mcp_bridge import AmapMcpBridge

async def test_fallback():
    async with AmapMcpBridge("test-key").open_session() as session:
        assert session is None
""")
    result.assert_outcomes(passed=1, errors=1)
    result.stdout.fnmatch_lines(["*Unexpected external calls: MCP*"])


def test_explicit_fakes_can_replace_guard(guarded_run):
    result = guarded_run("""
from contextlib import asynccontextmanager
from src.infrastructure.llm import client, mcp_bridge

async def test_explicit_fakes(monkeypatch):
    async def fake_completion(**kwargs):
        return "fixed response"

    @asynccontextmanager
    async def fake_transport(*args, **kwargs):
        yield "fixed streams"

    monkeypatch.setattr(client, "acompletion", fake_completion)
    monkeypatch.setattr(mcp_bridge, "streamable_http_client", fake_transport)
    assert await client.acompletion(model="test") == "fixed response"
    async with mcp_bridge.streamable_http_client("test") as streams:
        assert streams == "fixed streams"
""")
    result.assert_outcomes(passed=1)
