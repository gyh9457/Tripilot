"""AmapMcpBridge 单元测试：过滤、降级、超时、鉴权失败（不触网，Fake session）。"""

import asyncio
import time
from typing import Any

import pytest

from src.infrastructure.llm import mcp_bridge
from src.infrastructure.llm.mcp_bridge import AmapMcpBridge
from tests.map_tools import schema as tool_schema
from tests.map_tools import schemas


class _FakeContent:
    def __init__(self, text: str) -> None:
        self.type = "text"
        self.text = text


class _FakeTool:
    def __init__(self, name: str, description: str = "", schema: dict | None = None) -> None:
        self.name = name
        self.description = description
        self.input_schema = schema if schema is not None else (
            tool_schema(name) if name != "maps_schema_deeplink" else {})


class _FakeListResult:
    def __init__(self, tools: list[_FakeTool]) -> None:
        self.tools = tools


class _FakeCallResult:
    def __init__(self, text: str, is_error: bool = False) -> None:
        self.is_error = is_error
        self.content = [_FakeContent(text)]


class _FakeSession:
    def __init__(
        self,
        *,
        tools: list[_FakeTool] | None = None,
        call_result: _FakeCallResult | None = None,
        call_should_sleep: float = 0.0,
        list_raises: bool = False,
        call_raises: bool = False,
    ) -> None:
        self._tools = tools if tools is not None else [_FakeTool(t["function"]["name"], schema=t["function"]["parameters"]) for t in schemas()]
        self._call_result = call_result
        self._call_should_sleep = call_should_sleep
        self._list_raises = list_raises
        self._call_raises = call_raises
        self._call_count = 0

    async def initialize(self) -> None:
        return None

    async def __aenter__(self) -> "_FakeSession":
        return self

    async def __aexit__(self, *exc: Any) -> bool:
        return False

    async def list_tools(self) -> _FakeListResult:
        if self._list_raises:
            raise RuntimeError("connection refused")
        return _FakeListResult(self._tools)

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> _FakeCallResult:
        self._call_count += 1
        if self._call_raises:
            raise RuntimeError("auth failed")
        if self._call_should_sleep:
            await asyncio.sleep(self._call_should_sleep)
        assert self._call_result is not None
        return self._call_result


def _patch_session(
    monkeypatch: pytest.MonkeyPatch,
    session: _FakeSession,
    *,
    on_connect: Any = None,
    client_session_raises: bool = False,
) -> None:
    """用 Fake session 替换真实 MCP 连接，避免触网。

    on_connect: 每次建连时回调（用于断言连接复用）。
    client_session_raises: 让 ClientSession 构造失败（模拟端点不可达）。
    """

    class _Ctx:
        def __init__(self, sess: _FakeSession) -> None:
            self._sess = sess

        async def __aenter__(self):
            if on_connect is not None:
                on_connect()
            return (None, None)

        async def __aexit__(self, *exc: Any) -> bool:
            return False

    def fake_streamable_http_client(url: str, **kwargs: Any) -> _Ctx:
        return _Ctx(session)

    def fake_client_session(read_stream: Any, write_stream: Any) -> _FakeSession:
        if client_session_raises:
            raise RuntimeError("connection refused")
        return session

    monkeypatch.setattr(mcp_bridge, "streamable_http_client", fake_streamable_http_client)
    monkeypatch.setattr(mcp_bridge, "ClientSession", fake_client_session)


async def test_list_tools_filters_schema_prefix(monkeypatch: pytest.MonkeyPatch) -> None:
    session = _FakeSession(
        tools=[
            _FakeTool("maps_text_search"),
            _FakeTool("maps_schema_deeplink"),
            _FakeTool("maps_weather"),
        ]
    )
    _patch_session(monkeypatch, session)

    result = await AmapMcpBridge("key").list_tools()

    assert result is not None
    names = [t["function"]["name"] for t in result]
    assert names == ["maps_text_search", "maps_weather"]
    assert all(t["type"] == "function" for t in result)


async def test_list_tools_connection_failure_returns_none(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = _FakeSession(list_raises=True)
    _patch_session(monkeypatch, session)

    result = await AmapMcpBridge("key").list_tools()

    assert result is None


async def test_call_tool_extracts_text_without_logging_result(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    sensitive_result = "sensitive-tool-result"
    session = _FakeSession(call_result=_FakeCallResult(sensitive_result))
    _patch_session(monkeypatch, session)

    result = await AmapMcpBridge("key").call_tool("maps_text_search", {"keywords": "东京"})

    assert result == sensitive_result
    assert sensitive_result not in caplog.text


async def test_call_tool_error_result_returns_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    session = _FakeSession(call_result=_FakeCallResult("boom", is_error=True))
    _patch_session(monkeypatch, session)

    result = await AmapMcpBridge("key").call_tool("maps_text_search", {"keywords": "鼓浪屿"})

    assert result == ""


async def test_call_tool_timeout_returns_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    # 缩短超时，让慢调用触发 wait_for 超时
    monkeypatch.setattr(mcp_bridge, "_CALL_TIMEOUT_SECONDS", 0.05)
    session = _FakeSession(call_result=_FakeCallResult("late"), call_should_sleep=0.3)
    _patch_session(monkeypatch, session)

    result = await AmapMcpBridge("key").call_tool("maps_text_search", {"keywords": "鼓浪屿"})

    assert result == ""


async def test_call_tool_auth_failure_returns_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    session = _FakeSession(call_raises=True)
    _patch_session(monkeypatch, session)

    result = await AmapMcpBridge("key").call_tool("maps_text_search", {"keywords": "鼓浪屿"})

    assert result == ""


async def test_open_session_reuses_single_connection(monkeypatch: pytest.MonkeyPatch) -> None:
    """一次生成内多次工具调用必须共用同一条连接（根治项 1）。"""
    connects: list[int] = []
    session = _FakeSession(call_result=_FakeCallResult("鼓浪屿"))
    _patch_session(monkeypatch, session, on_connect=lambda: connects.append(1))

    bridge = AmapMcpBridge("key")
    async with bridge.open_session() as mcp:
        assert mcp is not None
        assert await mcp.call_tool("maps_text_search", {"keywords": "a"}) == "鼓浪屿"
        assert await mcp.call_tool("maps_geo", {"address": "鼓浪屿"}) == "鼓浪屿"
        assert await mcp.call_tool("maps_weather", {"city": "厦门"}) == "鼓浪屿"

    assert len(connects) == 1  # 3 次调用只建连 1 次


async def test_open_session_unavailable_yields_none(monkeypatch: pytest.MonkeyPatch) -> None:
    """端点不可达时 yield None，由调用方降级纯模型，不抛异常。"""
    _patch_session(monkeypatch, _FakeSession(), client_session_raises=True)

    async with AmapMcpBridge("key").open_session() as mcp:
        assert mcp is None


async def test_disabled_key_returns_none_and_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    bridge = AmapMcpBridge(None)  # 未配置 key

    assert await bridge.list_tools() is None
    assert await bridge.call_tool("maps_text_search", {"keywords": "鼓浪屿"}) == ""
    async with bridge.open_session() as mcp:
        assert mcp is None


async def test_call_tool_rate_limiter_throttles_excess(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """连续调用超过免费配额(3/s)时，令牌桶应把后续调用节流到约 1/3s 间隔。"""
    session = _FakeSession(call_result=_FakeCallResult("ok"))
    _patch_session(monkeypatch, session)

    bridge = AmapMcpBridge("key")
    async with bridge.open_session() as mcp:
        assert mcp is not None
        await mcp.list_tools()  # 填充 schema 缓存，避免守卫拦截
        start = time.monotonic()
        # burst=3，第 4 次调用需等待一个令牌周期(≈1/3s)
        for _ in range(4):
            await mcp.call_tool("maps_text_search", {"keywords": "x"})
        elapsed = time.monotonic() - start
    # 前 3 次瞬时，第 4 次被节流约 0.33s；留余量判 ≥0.2s
    assert elapsed >= 0.2


async def test_call_tool_retries_on_rate_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    """高德返回 CUQPS 限流错误时，call_tool 应退避重试而非直接返空串；
    重试耗尽才返回空串，且真实调用次数 = 1 + 重试次数。"""
    monkeypatch.setattr(mcp_bridge, "_RATE_LIMIT_BACKOFF_BASE", 0.01)  # 加速测试
    session = _FakeSession(
        call_result=_FakeCallResult(
            "API 调用失败：CUQPS_HAS_EXCEEDED_THE_LIMIT", is_error=True
        )
    )
    _patch_session(monkeypatch, session)

    result = await AmapMcpBridge("key").call_tool("maps_text_search", {"keywords": "x"})

    assert result == ""
    assert session._call_count == mcp_bridge._RATE_LIMIT_MAX_RETRIES + 1


def _metric_points(reader, name):
    data = reader.get_metrics_data()
    return [point for resource in data.resource_metrics for scope in resource.scope_metrics
            for metric in scope.metrics if metric.name == name for point in metric.data.data_points] if data else []


@pytest.mark.parametrize("outcome,error_type", [("success", "none"), ("empty", "mcp_empty_result"),
                                                 ("transport", "mcp_transport"), ("timeout", "mcp_timeout"),
                                                 ("validation", "missing_required"), ("rate", "mcp_rate_limited")])
async def test_mcp_metrics_record_one_logical_result(metric_reader, monkeypatch, outcome, error_type):
    monkeypatch.setattr(mcp_bridge, "_CALL_TIMEOUT_SECONDS", 0.001)
    monkeypatch.setattr(mcp_bridge, "_RATE_LIMIT_BACKOFF_BASE", 0)
    session = _FakeSession(call_result=_FakeCallResult(
        "EXCEEDED_THE_LIMIT" if outcome == "rate" else "" if outcome == "empty" else "ok",
        is_error=outcome == "rate"), call_raises=outcome == "transport",
        call_should_sleep=0.1 if outcome == "timeout" else 0)
    cache = mcp_bridge._SchemaCache()
    cache.value = schemas()
    await mcp_bridge.McpSession(session, cache).call_tool(
        "maps_text_search", {} if outcome == "validation" else {"keywords": "鼓浪屿"})
    points = _metric_points(metric_reader, "tripilot.mcp.calls")
    assert [(dict(p.attributes), p.value) for p in points] == [
        ({"result": "success" if outcome == "success" else "invalid_arguments" if outcome == "validation" else "failure", "error_type": error_type, "requested": outcome != "validation"}, 1)]
    assert sum(p.count for p in _metric_points(metric_reader, "tripilot.mcp.duration")) == 1
    assert sum(p.value for p in _metric_points(metric_reader, "tripilot.mcp.retries")) == (3 if outcome == "rate" else 0)


async def test_mcp_metrics_rate_retry_success_is_one_call(metric_reader, monkeypatch):
    monkeypatch.setattr(mcp_bridge, "_RATE_LIMIT_BACKOFF_BASE", 0)
    class Session:
        calls = 0
        async def call_tool(self, name, arguments):
            self.calls += 1
            return _FakeCallResult("EXCEEDED_THE_LIMIT", is_error=True) if self.calls == 1 else _FakeCallResult("ok")
    cache = mcp_bridge._SchemaCache()
    cache.value = schemas()
    assert await mcp_bridge.McpSession(Session(), cache).call_tool("maps_text_search", {"keywords": "鼓浪屿"}) == "ok"
    assert sum(p.value for p in _metric_points(metric_reader, "tripilot.mcp.calls")) == 1
    assert sum(p.value for p in _metric_points(metric_reader, "tripilot.mcp.retries")) == 1


async def test_mcp_metrics_cancellation_records_failure_and_preserves_cancel(metric_reader):
    class Session:
        async def call_tool(self, name, arguments):
            raise asyncio.CancelledError()
    cache = mcp_bridge._SchemaCache()
    cache.value = schemas()
    with pytest.raises(asyncio.CancelledError):
        await mcp_bridge.McpSession(Session(), cache).call_tool("maps_text_search", {"keywords": "鼓浪屿"})
    points = _metric_points(metric_reader, "tripilot.mcp.calls")
    assert [(dict(p.attributes), p.value) for p in points] == [({"result": "failure", "error_type": "worker_cancelled", "requested": True}, 1)]
    assert sum(p.count for p in _metric_points(metric_reader, "tripilot.mcp.duration")) == 1


async def test_cancel_requested_blocks_next_tool_even_before_monitor_poll(monkeypatch):
    from unittest.mock import AsyncMock
    from uuid import uuid4

    from src.application.operation_context import operation_context
    from src.domain.exceptions import PlanningAdmissionError
    from src.domain.interfaces.planning_operations import PlanningOperation

    operations = AsyncMock()
    operations.cancellation_requested.return_value = True
    monkeypatch.setattr(mcp_bridge, "get_planning_operations", lambda: operations)
    session = _FakeSession(call_result=_FakeCallResult("unused"))
    wrapped = mcp_bridge.McpSession(session, mcp_bridge._SchemaCache())
    op = PlanningOperation(uuid4(), "running")
    with operation_context(op), pytest.raises(PlanningAdmissionError) as caught:
        await wrapped.call_tool("maps_text_search", {"keywords": "鼓浪屿"})
    assert caught.value.code == "operation_cancelled"
    assert session._call_count == 0
