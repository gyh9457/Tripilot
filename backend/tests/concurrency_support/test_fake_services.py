"""Exercise the test supplier through real loopback HTTP and MCP transports."""

import asyncio
import socket
from contextlib import asynccontextmanager

import httpx
import pytest
import uvicorn
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.exceptions import MCPError
from starlette.requests import Request

from src.infrastructure.llm.prompts import REQUIREMENT_SYSTEM_PROMPT, SYSTEM_PROMPT
from src.infrastructure.llm.schemas import TripPlan
from tests.browser_support.fake_services import create_app


@asynccontextmanager
async def supplier(**kwargs):
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    port = listener.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(create_app(**kwargs), log_level="error", lifespan="on"))
    task = asyncio.create_task(server.serve(sockets=[listener]))
    try:
        async with asyncio.timeout(5):
            while not server.started:
                await asyncio.sleep(0.01)
        async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}") as client:
            yield client
    finally:
        server.should_exit = True
        await asyncio.wait_for(task, 5)


def requirement_request():
    return {"model": "gpt-4o-mini", "messages": [
        {"role": "system", "content": REQUIREMENT_SYSTEM_PROMPT},
        {"role": "user", "content": "想去厦门玩两天，两人同行，喜欢文化"},
    ]}


async def wait_current(client, group, value):
    async with asyncio.timeout(3):
        while True:
            response = await client.get("/control/concurrency")
            assert response.status_code == 200
            snapshot = response.json()
            if snapshot["counters"][group]["current"] == value:
                return snapshot
            await asyncio.sleep(0.01)


@pytest.mark.asyncio
async def test_blocked_http_calls_count_overlap_release_and_refuse_active_reset():
    async with supplier() as client:
        configured = await client.post("/control/configure", json={"operations": {
            "llm.requirement_incomplete": {"block": True},
        }})
        assert configured.status_code == 200
        calls = [asyncio.create_task(client.post("/v1/chat/completions", json=requirement_request())) for _ in range(2)]
        try:
            held = await wait_current(client, "llm", 2)
            assert held["counters"]["llm"]["peak"] == 2
            assert all(not call.done() for call in calls)
            assert (await client.post("/control/reset", json={"scenario": "success"})).status_code == 409
            assert (await client.post("/control/configure", json={"operations": {}})).status_code == 409
        finally:
            await client.post("/control/release", json={"operations": ["llm.requirement_incomplete"]})
        assert [response.status_code for response in await asyncio.gather(*calls)] == [200, 200]
        ended = await wait_current(client, "llm", 0)
        assert [event["event"] for event in ended["journal"]] == ["start", "start", "end", "end"]
        assert len({event["call_id"] for event in ended["journal"]}) == 2
        assert all(event["outcome"] == "success" for event in ended["journal"] if event["event"] == "end")
        assert (await client.post("/control/reset", json={"scenario": "success"})).status_code == 200
        assert (await client.get("/control/concurrency")).json()["journal"] == []


@pytest.mark.asyncio
async def test_injected_http_failure_is_distinct_from_protocol_violation():
    async with supplier() as client:
        assert (await client.post("/control/configure", json={"operations": {
            "llm.requirement_incomplete": {"outcome": "http500", "delay_seconds": 0.01},
        }})).status_code == 200
        assert (await client.post("/v1/chat/completions", json=requirement_request())).status_code == 500
        snapshot = await wait_current(client, "llm", 0)
        assert snapshot["journal"][-1]["outcome"] == "http500"
        assert (await client.get("/control/records")).json()["violations"] == []
        unknown = requirement_request()
        unknown["messages"][-1]["content"] = "去北京"
        assert (await client.post("/v1/chat/completions", json=unknown)).status_code == 400
        assert (await client.get("/control/records")).json()["violations"]


@pytest.mark.asyncio
async def test_client_timeout_releases_inflight_without_supplier_success():
    async with supplier() as client:
        assert (await client.post("/control/configure", json={"operations": {
            "llm.requirement_incomplete": {"outcome": "timeout"},
        }})).status_code == 200
        with pytest.raises(httpx.ReadTimeout):
            await client.post("/v1/chat/completions", json=requirement_request(), timeout=0.1)
        snapshot = await wait_current(client, "llm", 0)
        assert snapshot["journal"][-1]["outcome"] == "disconnected"
        assert (await client.get("/control/records")).json()["violations"] == []


@pytest.mark.asyncio
async def test_supplier_watchdog_cannot_turn_unreleased_barrier_into_success():
    async with supplier() as client:
        await client.post("/control/configure", json={"operations": {
            "llm.requirement_incomplete": {"block": True, "timeout_seconds": 0.05},
        }})
        response = await client.post("/v1/chat/completions", json=requirement_request())
        assert response.status_code == 504
        snapshot = await wait_current(client, "llm", 0)
        assert snapshot["journal"][-1]["outcome"] == "timeout"


@pytest.mark.asyncio
async def test_real_mcp_session_and_tool_call_are_blocked_counted_and_closed():
    async with supplier(browser_gate=False, stateful_mcp=True) as client:
        assert (await client.post("/control/configure", json={"operations": {
            "mcp.tools/call": {"block": True},
        }})).status_code == 200
        async with (
            streamable_http_client(str(client.base_url).rstrip("/") + "/mcp") as (read, write),
            ClientSession(read, write) as session,
        ):
            await session.initialize()
            assert [tool.name for tool in (await session.list_tools()).tools] == ["maps_text_search"]
            call = asyncio.create_task(session.call_tool("maps_text_search", {"keywords": "鼓浪屿", "city": "厦门"}))
            try:
                held = await wait_current(client, "mcp", 1)
                assert held["counters"]["mcp_sessions"]["current"] == 1
                assert not call.done()
            finally:
                await client.post("/control/release", json={"operations": ["mcp.tools/call"]})
            result = await call
            assert not result.is_error
            assert "鼓浪屿" in result.content[0].text
        ended = await wait_current(client, "mcp_sessions", 0)
        assert ended["counters"]["mcp"]["current"] == 0
        assert ended["counters"]["mcp_sessions"]["peak"] == 1
        assert (await client.get("/control/records")).json()["violations"] == []


@pytest.mark.asyncio
async def test_unknown_control_operation_cannot_silently_disable_fixture():
    async with supplier() as client:
        assert (await client.post("/control/configure", json={"operations": {
            "llm.unknown": {"block": True},
        }})).status_code == 422
        assert (await client.post("/control/release", json={"operations": ["mcp.unknown"]})).status_code == 422


@pytest.mark.asyncio
async def test_direct_generation_accepts_only_exact_fixed_trip_parameters():
    prompt = ("目的地：厦门，中国\n日期：2099-05-01 到 2099-05-02，共 2 天\n"
              "兴趣偏好：文化\n预算水平：medium\n旅行节奏：moderate")
    payload = {"model": "gpt-4o-mini", "messages": [
        {"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": prompt},
    ], "tools": [{"type": "function", "function": {"name": "maps_text_search", "parameters": {
        "type": "object", "properties": {"keywords": {"type": "string"}}, "required": ["keywords"],
    }}}]}
    async with supplier(browser_gate=False) as client:
        response = await client.post("/v1/chat/completions", json=payload)
        assert response.status_code == 200
        assert response.json()["choices"][0]["message"]["tool_calls"][0]["function"]["name"] == "maps_text_search"
        payload["messages"][-1]["content"] = prompt.replace("文化", "美食")
        assert (await client.post("/v1/chat/completions", json=payload)).status_code == 400
        assert (await client.get("/control/records")).json()["violations"]


@pytest.mark.asyncio
async def test_legacy_parse_wrapper_is_recognized_without_accepting_unknown_text():
    payload = requirement_request()
    payload["messages"][-1]["content"] = "请从以下需求中抽取行程参数:\n想去厦门玩两天，两人同行，喜欢文化"
    async with supplier() as client:
        assert (await client.post("/v1/chat/completions", json=payload)).status_code == 200
        payload["messages"][-1]["content"] += "，预算十万"
        assert (await client.post("/v1/chat/completions", json=payload)).status_code == 400


@pytest.mark.asyncio
async def test_mcp_initialize_counts_session_before_response_and_releases_on_cancel():
    async with supplier(browser_gate=False, stateful_mcp=True) as client:
        await client.post("/control/configure", json={"operations": {"mcp.initialize": {"block": True}}})

        async def initialize():
            async with (
                streamable_http_client(str(client.base_url).rstrip("/") + "/mcp") as (read, write),
                ClientSession(read, write) as session,
            ):
                await session.initialize()

        call = asyncio.create_task(initialize())
        try:
            snapshot = await wait_current(client, "mcp", 1)
            assert snapshot["counters"]["mcp_sessions"]["current"] == 1
        finally:
            call.cancel()
            await asyncio.gather(call, return_exceptions=True)
        await wait_current(client, "mcp", 0)
        await wait_current(client, "mcp_sessions", 0)


@pytest.mark.asyncio
async def test_mcp_stream_disconnect_without_delete_releases_observed_session():
    async with supplier(browser_gate=False, stateful_mcp=True) as client:
        async with (
            streamable_http_client(str(client.base_url).rstrip("/") + "/mcp", terminate_on_close=False) as (read, write),
            ClientSession(read, write) as session,
        ):
            await session.initialize()
            await session.list_tools()
            assert (await wait_current(client, "mcp_sessions", 1))["counters"]["mcp_sessions"]["peak"] == 1
        snapshot = await wait_current(client, "mcp_sessions", 0)
        assert any(event.get("outcome") == "disconnected" and event["group"] == "mcp_sessions"
                   for event in snapshot["journal"])


@pytest.mark.asyncio
@pytest.mark.parametrize("operation", ["mcp.initialize", "mcp.tools/list"])
@pytest.mark.parametrize("outcome", ["http500", "timeout"])
async def test_configured_mcp_failure_allows_only_exact_controlled_model_fallback(operation, outcome):
    payload = {"model": "gpt-4o-mini", "messages": [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": (
            "目的地：厦门，中国\n日期：2099-05-01 到 2099-05-02，共 2 天\n"
            "兴趣偏好：文化\n预算水平：medium\n旅行节奏：moderate"
        )},
    ]}
    async with supplier(browser_gate=False, stateful_mcp=True) as client:
        await client.post("/control/configure", json={"operations": {
            operation: {"outcome": outcome, "timeout_seconds": 0.05},
            "llm.generation_fallback": {"block": True},
        }})
        async with (
            streamable_http_client(str(client.base_url).rstrip("/") + "/mcp") as (read, write),
            ClientSession(read, write) as session,
        ):
            with pytest.raises(MCPError):
                if operation == "mcp.tools/list":
                    await session.initialize()
                    await session.list_tools()
                else:
                    await session.initialize()
        await wait_current(client, "mcp_sessions", 0)
        request = asyncio.create_task(client.post("/v1/chat/completions", json=payload))
        try:
            snapshot = await wait_current(client, "llm", 1)
            assert snapshot["counters"]["llm.generation_fallback"]["current"] == 1
            assert not request.done()
        finally:
            await client.post("/control/release", json={"operations": ["llm.generation_fallback"]})
        response = await request
        assert response.status_code == 200
        plan = TripPlan.model_validate_json(response.json()["choices"][0]["message"]["content"])
        assert [day.items[0].name for day in plan.days] == ["鼓浪屿", "南普陀寺"]
        assert (await client.get("/control/records")).json()["violations"] == []
        snapshot = await wait_current(client, "llm", 0)
        assert any(event["operation"] == operation and event.get("outcome") == outcome
                   for event in snapshot["journal"])
        payload["messages"][-1]["content"] = payload["messages"][-1]["content"].replace("厦门", "北京")
        assert (await client.post("/v1/chat/completions", json=payload)).status_code == 400
        assert (await client.get("/control/records")).json()["violations"]


@pytest.mark.asyncio
async def test_mcp_get_reconnect_same_session_counts_live_transport_and_refuses_reset():
    async with supplier(browser_gate=False, stateful_mcp=True) as client:
        response = await client.post("/mcp", headers={"Accept": "application/json, text/event-stream"}, json={
            "jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
                "protocolVersion": "2025-11-25", "capabilities": {},
                "clientInfo": {"name": "concurrency-reconnect", "version": "1"},
            },
        })
        assert response.status_code == 200
        session_id = response.headers["mcp-session-id"]
        protocol = response.json()["result"]["protocolVersion"]
        headers = {"Accept": "application/json, text/event-stream", "mcp-session-id": session_id,
                   "mcp-protocol-version": protocol}
        await client.post("/mcp", headers=headers, json={"jsonrpc": "2.0", "method": "notifications/initialized"})
        async with client.stream("GET", "/mcp", headers=headers) as stream:
            assert stream.status_code == 200
            await wait_current(client, "mcp_sessions", 1)
        await wait_current(client, "mcp_sessions", 0)
        async with client.stream("GET", "/mcp", headers=headers) as reconnected:
            assert reconnected.status_code == 200
            observed = (await client.get("/control/concurrency")).json()
            assert observed["counters"]["mcp_sessions"]["current"] == 1
            assert (await client.post("/control/reset", json={"scenario": "success"})).status_code == 409
            assert (await client.post("/control/configure", json={"operations": {}})).status_code == 409
        await wait_current(client, "mcp_sessions", 0)
        assert (await client.delete("/mcp", headers=headers)).status_code == 200
        assert (await client.post("/control/reset", json={"scenario": "success"})).status_code == 200


@pytest.mark.asyncio
@pytest.mark.parametrize("operation", ["mcp.initialize", "mcp.tools/list"])
async def test_client_deadline_allows_immediate_fallback_before_supplier_observes_disconnect(operation, monkeypatch):
    observe_disconnect = asyncio.Event()
    original = Request.is_disconnected

    async def delayed_supplier_observation(request):
        # Keep only supplier disconnect observation behind an explicit barrier;
        # the real client still times out and closes its real HTTP transport.
        if request.url.path == "/mcp" and request.method == "POST" and not observe_disconnect.is_set():
            return False
        return await original(request)

    monkeypatch.setattr(Request, "is_disconnected", delayed_supplier_observation)
    payload = {"model": "gpt-4o-mini", "messages": [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": (
            "目的地：厦门，中国\n日期：2099-05-01 到 2099-05-02，共 2 天\n"
            "兴趣偏好：文化\n预算水平：medium\n旅行节奏：moderate"
        )},
    ]}
    async with supplier(browser_gate=False, stateful_mcp=True) as client:
        await client.post("/control/configure", json={"operations": {
            operation: {"outcome": "timeout", "timeout_seconds": 300},
        }})
        try:
            async with (
                streamable_http_client(str(client.base_url).rstrip("/") + "/mcp") as (read, write),
                ClientSession(read, write) as session,
            ):
                if operation == "mcp.tools/list":
                    await session.initialize()
                with pytest.raises(TimeoutError):
                    await asyncio.wait_for(
                        session.initialize() if operation == "mcp.initialize" else session.list_tools(),
                        timeout=0.1,
                    )
                # No sleep or supplier-cleanup polling between the client's
                # deadline and the application's next model request.
                response = await client.post("/v1/chat/completions", json=payload)
                assert response.status_code == 200
                plan = TripPlan.model_validate_json(response.json()["choices"][0]["message"]["content"])
                assert [day.items[0].name for day in plan.days] == ["鼓浪屿", "南普陀寺"]
                snapshot = (await client.get("/control/concurrency")).json()
                assert snapshot["counters"][operation]["current"] == 1
                assert not any(event["operation"] == operation and event["event"] == "end"
                               for event in snapshot["journal"])
                assert (await client.get("/control/records")).json()["violations"] == []
                payload["messages"][-1]["content"] = "目的地：北京，中国"
                assert (await client.post("/v1/chat/completions", json=payload)).status_code == 400
                assert (await client.get("/control/records")).json()["violations"]
                observe_disconnect.set()
        finally:
            observe_disconnect.set()
        await wait_current(client, "mcp", 0)
        await wait_current(client, "mcp_sessions", 0)


@pytest.mark.asyncio
@pytest.mark.parametrize("outcome", ["http500", "timeout"])
async def test_configuring_fault_without_actual_mcp_request_does_not_allow_fallback(outcome):
    payload = {"model": "gpt-4o-mini", "messages": [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": (
            "目的地：厦门，中国\n日期：2099-05-01 到 2099-05-02，共 2 天\n"
            "兴趣偏好：文化\n预算水平：medium\n旅行节奏：moderate"
        )},
    ]}
    async with supplier(browser_gate=False, stateful_mcp=True) as client:
        await client.post("/control/configure", json={"operations": {"mcp.initialize": {"outcome": outcome}}})
        assert (await client.post("/v1/chat/completions", json=payload)).status_code == 400
        snapshot = (await client.get("/control/concurrency")).json()
        assert snapshot["journal"] == []
        assert (await client.get("/control/records")).json()["violations"]


@pytest.mark.asyncio
async def test_cancellation_cannot_reference_a_request_never_observed_by_supplier():
    async with supplier(browser_gate=False, stateful_mcp=True) as client:
        response = await client.post("/mcp", headers={"Accept": "application/json, text/event-stream"}, json={
            "jsonrpc": "2.0", "method": "notifications/cancelled", "params": {"requestId": 999},
        })
        assert response.status_code == 400
        assert (await client.get("/control/records")).json()["violations"] == [
            "unexpected MCP cancellation request correlation",
        ]


@pytest.mark.asyncio
@pytest.mark.parametrize('fault', [{'outcome': 'http500'}, {'outcome': 'timeout'}, {'block': True}])
async def test_observed_controlled_model_failure_allows_exact_fallback_without_protocol_violation(fault):
    payload = {'model': 'gpt-4o-mini', 'messages': [
        {'role': 'system', 'content': SYSTEM_PROMPT},
        {'role': 'user', 'content': '目的地：厦门，中国\n日期：2099-05-01 到 2099-05-02，共 2 天\n兴趣偏好：文化\n预算水平：medium\n旅行节奏：moderate'},
    ], 'tools': [{'type': 'function', 'function': {'name': 'maps_text_search', 'parameters': {
        'type': 'object', 'properties': {'keywords': {'type': 'string'}}, 'required': ['keywords'],
    }}}]}
    async with supplier(browser_gate=False) as client:
        await client.post('/control/configure', json={'operations': {
            'llm.generation_tools': {**fault, 'timeout_seconds': .05},
            'llm.generation_fallback': {'outcome': 'http500'},
        }})
        first = await client.post('/v1/chat/completions', json=payload)
        assert first.status_code in (500, 504)
        payload.pop('tools')
        fallback = await client.post('/v1/chat/completions', json=payload)
        assert fallback.status_code == 500
        assert (await client.get('/control/records')).json()['violations'] == []
        payload['messages'][-1]['content'] = '目的地：北京，中国'
        assert (await client.post('/v1/chat/completions', json=payload)).status_code == 400


@pytest.mark.asyncio
async def test_unobserved_configured_model_failure_does_not_authorize_fallback():
    payload = {'model': 'gpt-4o-mini', 'messages': [
        {'role': 'system', 'content': SYSTEM_PROMPT},
        {'role': 'user', 'content': '目的地：厦门，中国\n日期：2099-05-01 到 2099-05-02，共 2 天\n兴趣偏好：文化\n预算水平：medium\n旅行节奏：moderate'},
    ]}
    async with supplier(browser_gate=False) as client:
        await client.post('/control/configure', json={'operations': {'llm.generation_tools': {'outcome': 'http500'}}})
        assert (await client.post('/v1/chat/completions', json=payload)).status_code == 400
        assert (await client.get('/control/records')).json()['violations']
