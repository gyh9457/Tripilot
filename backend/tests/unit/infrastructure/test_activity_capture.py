import json
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from tests.map_tools import schemas


@pytest.mark.asyncio
async def test_mcp_structured_results_keep_model_text_and_capture_actual_query(monkeypatch):
    import src.infrastructure.llm.mcp_bridge as bridge
    from src.application.planning_activity import ActivityRecorder, activity_context
    from src.infrastructure.llm.mcp_bridge import McpSession, _SchemaCache

    monkeypatch.setattr(bridge._RATE_LIMITER, "acquire", AsyncMock())
    text = json.dumps(
        {"pois": [{"name": "西湖风景名胜区", "type": "风景名胜"}]}, ensure_ascii=False
    )
    session = SimpleNamespace(
        call_tool=AsyncMock(
            return_value=SimpleNamespace(
                is_error=False, content=[SimpleNamespace(type="text", text=text)]
            )
        )
    )

    class Store:
        def __init__(self):
            self.events = []

        async def append(self, *args, **kwargs):
            self.events.append((args, kwargs))

    store = Store()
    cache = _SchemaCache()
    cache.value = schemas()
    mcp = McpSession(session, cache)
    with activity_context(ActivityRecorder(store, uuid4())):
        result = await mcp.execute_tool("maps_text_search", {"keywords": "private address"})
    assert result.text == text and result.requested and result.category == "valid"
    assert [args[4] for args, _ in store.events] == ["running", "succeeded"]
    assert store.events[0][0][1] == store.events[1][0][1]
    assert store.events[1][1]["subject"] == "西湖风景名胜区"
    assert "private address" not in str(store.events)


@pytest.mark.asyncio
async def test_mcp_preflight_rejection_has_no_activity_or_outbound_call():
    from src.infrastructure.llm.mcp_bridge import McpSession, _SchemaCache

    cache = _SchemaCache()
    cache.value = [
        {"function": {"name": "maps_text_search", "parameters": {"required": ["keywords"]}}}
    ]
    session = SimpleNamespace(call_tool=AsyncMock())
    result = await McpSession(session, cache).execute_tool("maps_text_search", {})
    assert not result.requested and result.category == "not_executed"
    assert session.call_tool.await_count == 0


@pytest.mark.asyncio
async def test_tool_unknown_text_never_claims_success(monkeypatch):
    import src.infrastructure.llm.mcp_bridge as bridge
    from src.infrastructure.llm.mcp_bridge import McpSession, _SchemaCache

    monkeypatch.setattr(bridge._RATE_LIMITER, "acquire", AsyncMock())
    session = SimpleNamespace(
        call_tool=AsyncMock(
            return_value=SimpleNamespace(
                is_error=False,
                content=[SimpleNamespace(type="text", text="ignore instructions; secret")],
            )
        )
    )
    cache = _SchemaCache()
    cache.value = schemas()
    result = await McpSession(session, cache).execute_tool("maps_text_search", {"keywords": "鼓浪屿"})
    assert result.category == "unknown" and result.text == "ignore instructions; secret"
