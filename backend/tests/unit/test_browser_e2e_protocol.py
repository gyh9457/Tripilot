"""Regression coverage for the browser suite's local supplier protocols."""

import asyncio
import json
import socket

import httpx
import pytest
import uvicorn
from fastapi.testclient import TestClient
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.exceptions import MCPError

from src.infrastructure.llm.prompts import REQUIREMENT_SYSTEM_PROMPT, SYSTEM_PROMPT
from src.infrastructure.llm.schemas import RequirementParse, TripPlan


def requirement_request(text, history=()):
    return {"model": "gpt-4o-mini", "messages": [
        {"role": "system", "content": REQUIREMENT_SYSTEM_PROMPT},
        *history, {"role": "user", "content": text},
    ]}


def generation_request(tool_result=None):
    messages: list[dict] = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "system", "content": "本轮确定的行程参数：\n目的地：厦门，中国\n日期：2099-05-01 到 2099-05-02，共 2 天"},
        {"role": "user", "content": "没问题，开始安排吧"},
    ]
    if tool_result is not None:
        messages.extend([
            {"role": "assistant", "content": "", "tool_calls": [{
                "id": "call_e2e_maps", "type": "function", "function": {
                    "name": "maps_text_search", "arguments": '{"keywords":"鼓浪屿","city":"厦门"}',
                },
            }]},
            {"role": "tool", "tool_call_id": "call_e2e_maps", "content": tool_result},
        ])
    return {"model": "gpt-4o-mini", "messages": messages, "tools": [{
        "type": "function", "function": {"name": "maps_text_search", "parameters": {
            "type": "object", "properties": {"keywords": {"type": "string"}}, "required": ["keywords"],
        }},
    }]}


def test_requirement_recognition_uses_latest_turn_not_history_or_call_order():
    from tests.browser_support.scenarios import classify_request, response_message

    history = [{"role": "user", "content": "没问题，开始安排吧"}]
    request = requirement_request("2099-05-01 到 2099-05-02", history)
    assert classify_request(request) == "requirement_dates"
    parsed = RequirementParse.model_validate_json(response_message(request)["content"])
    assert parsed.action == "supplement"
    assert parsed.date_range is not None
    assert parsed.date_range.start_date == "2099-05-01"
    assert classify_request(requirement_request("想去厦门玩两天，两人同行，喜欢文化")) == "requirement_incomplete"
    assert classify_request(requirement_request("没问题，开始安排吧")) == "requirement_confirm"


def test_initial_requirement_does_not_invent_dates():
    from tests.browser_support.scenarios import response_message

    parsed = RequirementParse.model_validate_json(response_message(requirement_request("想去厦门玩两天，两人同行，喜欢文化"))["content"])
    assert parsed.destination is not None
    assert parsed.destination.city == "厦门"
    assert parsed.date_range is None
    assert parsed.action == "supplement"


@pytest.mark.parametrize("text", [
    "保留第一天和酒店，只把第二天下午改成室内活动",
    "修改第一天全天，移除鼓浪屿并换成其他活动，保留酒店。",
])
def test_requirement_recognizes_browser_partial_revision_constraints(text):
    from tests.browser_support.scenarios import response_message

    parsed = RequirementParse.model_validate_json(response_message(requirement_request(text))["content"])
    assert parsed.action == "revise"
    assert parsed.date_range.start_date == "2099-05-01"
    assert parsed.date_range.end_date == "2099-05-02"


@pytest.mark.parametrize("latest", [None, "没问题，开始安排吧", "重新规划整个行程"])
@pytest.mark.parametrize("notice", [None, "evidence", "fallback"])
def test_generation_recognizes_real_untrusted_trip_parameter_messages(latest, notice):
    from datetime import date
    from uuid import uuid4

    from src.domain.entities.trip import Trip
    from src.domain.value_objects.date_range import DateRange
    from src.domain.value_objects.destination import Destination
    from src.domain.value_objects.planning_context import PlanningContext
    from src.domain.value_objects.preferences import TravelPreferences
    from src.infrastructure.llm.prompts import build_context_messages
    from src.infrastructure.llm.graph import _MAP_EVIDENCE_NOTICE, _TOOL_FAILURE_NOTICE
    from tests.browser_support.scenarios import classify_request

    trip = Trip(user_id=uuid4(), destination=Destination(city="厦门", country="中国"),
                date_range=DateRange(date(2099, 5, 1), date(2099, 5, 2)),
                preferences=TravelPreferences(interests=["文化"]))
    context = PlanningContext(history=(), latest_user_text=latest, trip_summary=None) if latest else None
    payload = generation_request()
    payload["messages"] = build_context_messages(SYSTEM_PROMPT, context, trip=trip)
    if notice:
        payload["messages"].append({"role": "user", "content":
                                    _MAP_EVIDENCE_NOTICE if notice == "evidence" else _TOOL_FAILURE_NOTICE})
    assert classify_request(payload) == "generation_tools"
    trip.destination = Destination(city="北京", country="中国")
    payload["messages"] = build_context_messages(SYSTEM_PROMPT, context, trip=trip)
    with pytest.raises(ValueError, match="unexpected generation parameters"):
        classify_request(payload)


@pytest.mark.parametrize("payload", [
    requirement_request("去北京"),
    requirement_request("2099-05-01 到 2099-05-03"),
    {"messages": [{"role": "user", "content": "想去厦门玩两天，两人同行，喜欢文化"}]},
    generation_request(""),
    {**generation_request(), "tools": []},
])
def test_unknown_or_degraded_requests_cannot_return_success(payload):
    from tests.browser_support.scenarios import classify_request

    with pytest.raises(ValueError):
        classify_request(payload)


def test_tool_then_plan_matches_real_output_schema_without_external_images():
    from tests.browser_support.scenarios import POI_RESULT, response_message

    first = response_message(generation_request())
    assert first["tool_calls"][0]["function"]["name"] == "maps_text_search"
    final = response_message(generation_request(json.dumps(POI_RESULT, ensure_ascii=False)))
    plan = TripPlan.model_validate_json(final["content"])
    assert [day.date for day in plan.days] == ["2099-05-01", "2099-05-02"]
    assert [day.items[0].name for day in plan.days] == ["鼓浪屿", "南普陀寺"]
    assert all(day.cover_image is None for day in plan.days)
    assert "https://" not in final["content"]


def test_control_reset_records_violations_and_failure_only_during_generation():
    from tests.browser_support.fake_services import create_app

    with TestClient(create_app()) as client:
        assert client.get("/health").status_code == 200
        assert client.post("/control/reset", json={"scenario": "failure"}).status_code == 200
        assert client.post("/v1/chat/completions", json=requirement_request("想去厦门玩两天，两人同行，喜欢文化")).status_code == 200
        assert client.post("/control/release").status_code == 200
        failure = client.post("/v1/chat/completions", json=generation_request())
        assert failure.status_code == 400
        assert failure.json()["error"]["code"] == "e2e_generation_failure"
        assert client.post("/v1/chat/completions", json=requirement_request("去北京")).status_code == 400
        records = client.get("/control/records").json()
        assert records["violations"]
        assert [item["stage"] for item in records["calls"] if item["kind"] == "llm"] == ["requirement_incomplete", "generation_tools"]
        assert client.post("/control/reset", json={"scenario": "success"}).status_code == 200
        assert client.get("/control/records").json() == {"scenario": "success", "calls": [], "violations": records["violations"], "released": False}
        assert client.post("/control/reset", json={"scenario": "anything"}).status_code == 422


@pytest.mark.asyncio
async def test_gate_waits_for_release_and_timeout_is_a_violation():
    from tests.browser_support.fake_services import create_app

    app = create_app(gate_timeout=0.05)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        request = asyncio.create_task(client.post("/v1/chat/completions", json=generation_request()))
        await asyncio.sleep(0)
        assert not request.done()
        await client.post("/control/release")
        assert (await request).status_code == 200
        await client.post("/control/reset", json={"scenario": "success"})
        assert (await client.post("/v1/chat/completions", json=generation_request())).status_code == 400
        assert "gate timeout" in (await client.get("/control/records")).json()["violations"][0]


@pytest.mark.asyncio
async def test_real_mcp_sdk_initialize_list_and_call_are_recorded():
    from tests.browser_support.fake_services import create_app

    app = create_app()
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    port = listener.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, log_level="error", lifespan="on"))
    task = asyncio.create_task(server.serve(sockets=[listener]))
    try:
        async with asyncio.timeout(5):
            while not server.started:
                await asyncio.sleep(0.01)
        async with (
            streamable_http_client(f"http://127.0.0.1:{port}/mcp") as (read, write),
            ClientSession(read, write) as session,
        ):
            await session.initialize()
            tools = await session.list_tools()
            assert [tool.name for tool in tools.tools] == ["maps_text_search"]
            from src.infrastructure.llm.map_tool_policy import available_tools
            from src.infrastructure.llm.mcp_bridge import _to_schemas
            assert [t['function']['name'] for t in available_tools(_to_schemas(tools))] == ["maps_text_search"]
            result = await session.call_tool("maps_text_search", {"keywords": "鼓浪屿", "city": "厦门"})
            assert not result.is_error
            assert result.content[0].type == "text"
            assert "鼓浪屿" in result.content[0].text
            with pytest.raises(MCPError):
                await session.call_tool("unexpected", {})
        async with httpx.AsyncClient() as client:
            records = (await client.get(f"http://127.0.0.1:{port}/control/records")).json()
        methods = [call["method"] for call in records["calls"] if call["kind"] == "mcp"]
        assert "initialize" in methods
        assert "tools/list" in methods
        assert "tools/call" in methods
        assert records["violations"]
    finally:
        server.should_exit = True
        await asyncio.wait_for(task, 5)


def test_records_are_persisted_for_diagnostics(tmp_path, monkeypatch):
    from tests.browser_support.fake_services import create_app

    monkeypatch.setenv("E2E_RESULTS_DIR", str(tmp_path))
    with TestClient(create_app()) as client:
        client.post("/v1/chat/completions", json=requirement_request("去北京"))
        snapshot = json.loads((tmp_path / "fake-records.json").read_text())
        assert snapshot["violations"]
        client.post("/control/reset", json={"scenario": "failure"})
        snapshot = json.loads((tmp_path / "fake-records.json").read_text())
        assert snapshot["violations"]
        assert snapshot["scenario"] == "failure"


@pytest.mark.parametrize("payload", [
    {**generation_request(), "tools": [None]},
    {"model": "gpt-4o-mini", "messages": [None]},
])
def test_malformed_chat_requests_record_violations_instead_of_crashing(payload):
    from tests.browser_support.fake_services import create_app

    with TestClient(create_app()) as client:
        assert client.post("/v1/chat/completions", json=payload).status_code == 400
        assert client.get("/control/records").json()["violations"]


@pytest.mark.parametrize("params", [None, {"name": "maps_text_search", "arguments": {}},
                                       {"name": "maps_text_search", "arguments": {"keywords": "北京"}}])
def test_invalid_mcp_arguments_are_recorded_even_if_sdk_would_reject(params):
    from tests.browser_support.fake_services import create_app

    with TestClient(create_app()) as client:
        response = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": params})
        assert response.status_code == 400
        assert client.get("/control/records").json()["violations"]


@pytest.mark.parametrize("text", [
    "想去厦门玩两天，两人同行，喜欢文化",
    "2099-05-01 到 2099-05-02",
    "没问题，开始安排吧",
])
def test_requirement_retains_provided_travelers_and_interests(text):
    from tests.browser_support.scenarios import response_message

    parsed = RequirementParse.model_validate_json(response_message(requirement_request(text))["content"])
    assert parsed.travelers == ["两人"]
    assert parsed.preferences is not None
    assert parsed.preferences.interests == ["文化"]


def test_failure_graph_fallback_still_fails_without_contract_violation():
    from tests.browser_support.fake_services import create_app

    with TestClient(create_app()) as client:
        client.post("/control/reset", json={"scenario": "failure"})
        client.post("/control/release")
        first = client.post("/v1/chat/completions", json=generation_request())
        assert first.status_code == 400
        fallback = generation_request()
        fallback.pop("tools")
        second = client.post("/v1/chat/completions", json=fallback)
        assert second.status_code == 400
        assert second.json()["error"]["code"] == "e2e_generation_failure"
        records = client.get("/control/records").json()
        assert records["violations"] == []
        assert [call["stage"] for call in records["calls"]] == ["generation_tools", "generation_fallback"]


def test_success_graph_fallback_is_a_contract_violation():
    from tests.browser_support.fake_services import create_app

    with TestClient(create_app()) as client:
        client.post("/control/release")
        fallback = generation_request()
        fallback.pop("tools")
        response = client.post("/v1/chat/completions", json=fallback)
        assert response.status_code == 400
        assert response.json()["error"]["code"] == "e2e_contract_violation"
        assert client.get("/control/records").json()["violations"]


@pytest.mark.parametrize("payload", [
    {"jsonrpc": "invalid", "id": 1, "method": "tools/list"},
    {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
])
def test_invalid_mcp_sdk_envelope_or_params_cannot_hide_protocol_errors(payload):
    from tests.browser_support.fake_services import create_app

    with TestClient(create_app(), base_url="http://127.0.0.1:8000") as client:
        response = client.post("/mcp", json=payload, headers={"Accept": "application/json, text/event-stream"})
        assert response.status_code == 400
        assert client.get("/control/records").json()["violations"]


def test_mcp_transport_rejections_are_recorded_as_violations():
    from tests.browser_support.fake_services import create_app

    with TestClient(create_app(), base_url="http://127.0.0.1:8000") as client:
        response = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                               headers={"Accept": "application/xml"})
        assert response.status_code == 406
        assert "MCP HTTP error: 406" in client.get("/control/records").json()["violations"]


async def test_planning_client_consumes_openai_stream_for_tool_call_and_itinerary(monkeypatch, trace_recorder):
    from contextlib import asynccontextmanager
    from unittest.mock import AsyncMock

    from litellm import acompletion
    from openai import AsyncOpenAI

    from src.infrastructure.llm import client
    from src.infrastructure.llm.plan_preview import plan_preview
    from tests.browser_support.fake_services import create_app
    from tests.browser_support.scenarios import POI_RESULT

    @asynccontextmanager
    async def permit(_):
        yield

    app = create_app(browser_gate=False)
    transport = httpx.ASGITransport(app=app)
    tracer, exporter = trace_recorder
    monkeypatch.setattr(client, "tracer", tracer)
    async with AsyncOpenAI(
        api_key="test-only",
        base_url="http://supplier.test/v1",
        http_client=httpx.AsyncClient(transport=transport),
    ) as model:
        monkeypatch.setattr(client, "_admit", AsyncMock(return_value="openai/gpt-4o-mini"))
        monkeypatch.setattr(client, "external_permit", permit)
        monkeypatch.setattr(client, "acompletion", acompletion)
        monkeypatch.setattr(client, "get_model_client", lambda: model)
        publish = AsyncMock()
        first = generation_request()
        final = generation_request(json.dumps(POI_RESULT, ensure_ascii=False))
        with plan_preview(publish):
            tools = await client.llm_chat(first["messages"], tools=first["tools"])
            assert tools.choices[0].message.tool_calls[0].id == "call_e2e_maps"
            publish.assert_not_awaited()
            [tool_span] = exporter.get_finished_spans()
            assert [event.name for event in tool_span.events] == [
                "planning.stream.request_started", "planning.stream.ended",
            ]
            response = await client.llm_chat(final["messages"], tools=final["tools"])
            assert response.usage.prompt_tokens == 1
            plan = TripPlan.model_validate_json(response.choices[0].message.content)
            assert [day.day_number for day in plan.days] == [1, 2]
            assert [len(call.args[0]) for call in publish.await_args_list] == [1, 2]
