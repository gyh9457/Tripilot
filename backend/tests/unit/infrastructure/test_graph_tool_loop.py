"""graph._generate 工具循环单元测试：多轮回填、步数上限、熔断、降级、attempts 预算。"""

import contextlib
import json
from datetime import date
from typing import Any
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from litellm import ModelResponse
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from src.domain.entities.trip import Trip
from src.domain.services.text_redaction import redact_sensitive
from src.domain.value_objects.date_range import DateRange
from src.domain.value_objects.destination import Destination
from src.domain.value_objects.generation_progress import GenerationStage
from src.domain.value_objects.planning_context import ContextMessage, PlanningContext
from src.infrastructure.llm import client, graph, mcp_bridge
from src.infrastructure.llm.cover_image import CoverImageResolver
from src.infrastructure.llm.graph import (
    MAX_CONSECUTIVE_TOOL_FAILURES,
    MAX_TOOL_STEPS,
    _generate,
    _run_tool_loop,
    plan_itinerary,
)
from src.infrastructure.llm.knowledge import KnowledgeBundle
from src.infrastructure.observability.diagnostics import RedactingSpanExporter
from tests.map_tools import execution, schemas


def _day(number: int, name: str) -> dict:
    return {
        "day_number": number,
        "date": f"2026-09-0{number}",
        "items": [
            {
                "type": "attraction",
                "name": name,
                "description": f"{name}简介",
                "location": {"lat": 35.7148, "lng": 139.7967},
                "start_time": "09:00",
                "end_time": "11:00",
            }
        ],
    }


SAMPLE_JSON = json.dumps(
    {"days": [_day(1, "浅草寺"), _day(2, "晴空塔"), _day(3, "上野公园")]},
    ensure_ascii=False,
)


def make_trip() -> Trip:
    return Trip(
        user_id=uuid4(),
        destination=Destination("东京", "日本"),
        date_range=DateRange(date(2026, 9, 1), date(2026, 9, 3)),
    )


def make_state() -> dict:
    return {
        "trip": make_trip(),
        "user_prompt": "计划东京 3 日游",
        "plan": None,
        "errors": [],
        "attempts": 0,
        "messages": None,  # generation-hardening D2：首轮为 None，重试时由 _generate 回写复用
    }


# --- 轻量假 ModelResponse ---


class _Fn:
    def __init__(self, name: str, arguments: Any) -> None:
        self.name = name
        self.arguments = arguments


class _ToolCall:
    def __init__(self, call_id: str, name: str, arguments: Any) -> None:
        self.id = call_id
        self.function = _Fn(name, arguments)


class _Resp:
    def __init__(self, content: str, tool_calls: list[_ToolCall] | None = None) -> None:
        message = type("Msg", (), {"content": content, "tool_calls": tool_calls})()
        self.choices = [type("Choice", (), {"message": message})()]


# --- 假 MCP 会话（一次生成内复用，替代真实连接） ---


_NOT_GIVEN = object()


class _FakeMcpSession:
    """替代 `McpSession`：记录工具调用，并可按序返回预设结果。

    默认提供一份 schema；显式传 `tools=None` 表示「拿不到工具列表」（鉴权失败等）。
    """

    def __init__(self, handler, tools: Any = _NOT_GIVEN) -> None:
        self._handler = handler
        self._tools = (
            schemas()
            if tools is _NOT_GIVEN
            else tools
        )
        self.calls: list[tuple[str, dict]] = []

    async def list_tools(self) -> list[dict] | None:
        if self._tools is None:
            return None
        return self._tools

    async def call_tool(self, name, arguments):
        return (await self.execute_tool(name, arguments)).text

    async def execute_tool(self, name, arguments):
        self.calls.append((name, arguments))
        return execution(self._handler(name, arguments))


def patch_llm_chat(monkeypatch: pytest.MonkeyPatch, responses: list[_Resp]) -> list[dict]:
    """记录每次调用的 messages 与是否携带 tools，用于断言熔断行为。"""
    calls: list[dict] = []

    async def fake(
        messages: list[dict],
        *,
        tools: list[dict] | None = None,
        model: str | None = None,
        prompt_tracking=None,
    ):
        calls.append({"messages": [dict(m) for m in messages], "tools": tools,
                      "prompt_tracking": prompt_tracking})
        return responses[min(len(calls) - 1, len(responses) - 1)]

    monkeypatch.setattr(client, "llm_chat", fake)
    return calls


def patch_open_session(monkeypatch: pytest.MonkeyPatch, session: Any) -> None:
    """用假会话替换 `open_session`；传 None 模拟「MCP 不可用」。"""

    @contextlib.asynccontextmanager
    async def fake():
        yield session

    monkeypatch.setattr(mcp_bridge.amap_bridge, "open_session", fake)


# --- 测试 ---


@pytest.fixture
def graph_spans(monkeypatch):
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(RedactingSpanExporter(exporter)))
    # The decorators captured this proxy at import time.
    monkeypatch.setattr(graph.tracer, "_real_tracer", provider.get_tracer("test"))
    return exporter


def validation_events(exporter):
    return {
        (event.attributes["attempt"], event.attributes["stage"]): event.attributes
        for span in exporter.get_finished_spans()
        for event in span.events
        if event.name == "validation.result"
    }


@pytest.mark.parametrize(
    ("first_reply", "rejected_stage", "code"),
    [
        ("", "json", "json.empty_output"),
        ("SYNTHETIC_PRIVATE_RESPONSE", "json", "json.invalid"),
        ('{"input":"SYNTHETIC_PRIVATE_RESPONSE"}', "schema", "schema.missing_field"),
        ('{"days":"SYNTHETIC_PRIVATE_RESPONSE"}', "schema", "schema.expected_list"),
        ('{"days":[{"day_number":"SYNTHETIC_PRIVATE_RESPONSE"}]}', "schema", "schema.expected_integer"),
        ('{"days":[{"items":[{"name":123}]}]}', "schema", "schema.expected_string"),
    ],
)
async def test_exported_validation_identifies_rejected_output_and_successful_repair(
    monkeypatch, graph_spans, first_reply, rejected_stage, code,
):
    patch_open_session(monkeypatch, None)
    patch_llm_chat(monkeypatch, [_Resp(first_reply), _Resp(SAMPLE_JSON)])

    plan, _ = await plan_itinerary(make_trip())

    assert len(plan.days) == 3
    events = validation_events(graph_spans)
    assert events[1, rejected_stage]["outcome"] == "rejected"
    assert events[1, rejected_stage]["rule_codes"] == (code,)
    assert events[1, "itinerary"]["outcome"] == "skipped"
    assert events[2, "json"]["outcome"] == "passed"
    assert events[2, "schema"]["outcome"] == "passed"
    assert events[2, "itinerary"]["outcome"] == "passed"
    assert events[2, "knowledge"]["outcome"] == "skipped"
    exported = "\n".join(span.to_json() for span in graph_spans.get_finished_spans())
    assert "SYNTHETIC_PRIVATE_RESPONSE" not in exported


async def test_exported_validation_distinguishes_itinerary_and_knowledge_rejections(
    monkeypatch, graph_spans,
):
    patch_open_session(monkeypatch, None)
    monkeypatch.setattr(graph, "gather_knowledge", AsyncMock(return_value=KnowledgeBundle({})))
    first = json.dumps({"days": [_day(1, "浅草寺")]})
    corrected = json.loads(SAMPLE_JSON)
    item = corrected["days"][1]["items"][0]
    item["citation_ids"] = ["SYNTHETIC_PRIVATE_CITATION", "another-private-citation"]
    calls = patch_llm_chat(monkeypatch, [_Resp(first), _Resp(json.dumps(corrected))])

    with pytest.raises(graph.ItineraryPlanError, match="SYNTHETIC_PRIVATE_CITATION"):
        await plan_itinerary(make_trip())

    assert "实际输出了 1 天" in calls[1]["messages"][-1]["content"]
    events = validation_events(graph_spans)
    assert events[1, "itinerary"]["rule_codes"] == ("itinerary.day_count_mismatch",)
    assert events[2, "schema"]["outcome"] == "passed"
    assert events[2, "itinerary"]["outcome"] == "passed"
    assert events[2, "knowledge"]["outcome"] == "rejected"
    assert events[2, "knowledge"]["rule_codes"] == ("knowledge.citation_invalid",)
    assert events[2, "knowledge"]["error_count"] == 2
    exported = "\n".join(span.to_json() for span in graph_spans.get_finished_spans())
    assert "SYNTHETIC_PRIVATE_CITATION" not in exported


@pytest.mark.parametrize("ending", ["limit_reached", "finished", "circuit_breaker"])
async def test_exported_tool_loop_distinguishes_why_it_ended(monkeypatch, graph_spans, ending):
    calls = [_ToolCall("c", "maps_text_search", {"keywords": "东京"})]
    pending = _Resp("", calls)
    final = _Resp(SAMPLE_JSON)
    if ending == "limit_reached":
        responses = [pending] * MAX_TOOL_STEPS + [final]
    elif ending == "circuit_breaker":
        responses = [pending] * MAX_CONSECUTIVE_TOOL_FAILURES + [final]
    else:
        responses = [pending] * (MAX_TOOL_STEPS - 1) + [final]
    model_calls = patch_llm_chat(monkeypatch, responses)
    tool_result = "" if ending == "circuit_breaker" else "SYNTHETIC_PRIVATE_TOOL_RESULT"
    patch_open_session(monkeypatch, _FakeMcpSession(lambda _name, _args: tool_result))
    context = PlanningContext(
        history=(),
        latest_user_text="SYNTHETIC_PRIVATE_USER_REQUEST",
        trip_summary=None,
    )

    plan, _ = await plan_itinerary(make_trip(), context)

    assert len(plan.days) == 3
    events = [
        event for span in graph_spans.get_finished_spans() if span.name == "langgraph.generate"
        for event in span.events
    ]
    limit_events = [event for event in events if event.name == "tool_loop.limit_reached"]
    if ending == "limit_reached":
        assert model_calls[-1]["tools"] is None
        assert model_calls[-1]["prompt_tracking"].stage == "tool_finalization"
        [limit_event] = limit_events
        assert limit_event.attributes == {
            "attempt": 1, "steps": MAX_TOOL_STEPS, "max_steps": MAX_TOOL_STEPS,
        }
        assert events.index(limit_event) < next(
            index for index, event in enumerate(events) if event.name == "validation.result"
        )
    else:
        assert not limit_events
    assert any(event.name == "circuit_breaker.open" for event in events) == (
        ending == "circuit_breaker"
    )
    assert "SYNTHETIC_PRIVATE_USER_REQUEST" in repr(model_calls)
    if tool_result:
        assert tool_result in repr(model_calls)
    exported = "\n".join(span.to_json() for span in graph_spans.get_finished_spans())
    assert "SYNTHETIC_PRIVATE_USER_REQUEST" not in exported
    assert "SYNTHETIC_PRIVATE_TOOL_RESULT" not in exported


async def test_pure_model_reports_generation_and_validation_without_map(monkeypatch):
    patch_open_session(monkeypatch, None)
    patch_llm_chat(monkeypatch, [_Resp(SAMPLE_JSON)])
    stages = []
    async def report(stage):
        stages.append(stage)
    await plan_itinerary(make_trip(), progress=report)
    assert stages == [GenerationStage.GENERATING, GenerationStage.VALIDATING]


async def test_real_mcp_call_reports_map_boundary(monkeypatch):
    tc = [_ToolCall("c1", "maps_text_search", {"keywords": "东京"})]
    patch_llm_chat(monkeypatch, [_Resp("thinking", tc), _Resp(SAMPLE_JSON)])
    mcp = _FakeMcpSession(lambda _name, _args: "map result")
    patch_open_session(monkeypatch, mcp)
    stages = []
    async def report(stage):
        stages.append(stage)
    await plan_itinerary(make_trip(), progress=report)
    assert stages == [
        GenerationStage.GENERATING, GenerationStage.GATHERING_INFORMATION,
        GenerationStage.GENERATING, GenerationStage.VALIDATING,
    ]
    assert len(mcp.calls) == 1


async def test_validation_retry_returns_to_generating(monkeypatch):
    patch_open_session(monkeypatch, None)
    patch_llm_chat(monkeypatch, [_Resp("not json"), _Resp(SAMPLE_JSON)])
    stages = []
    async def report(stage):
        stages.append(stage)
    await plan_itinerary(make_trip(), progress=report)
    assert stages == [
        GenerationStage.GENERATING, GenerationStage.VALIDATING,
        GenerationStage.GENERATING, GenerationStage.VALIDATING,
    ]


async def test_tool_loop_runs_and_returns_final(monkeypatch: pytest.MonkeyPatch) -> None:
    tool_calls = [_ToolCall("c1", "maps_text_search", {"keywords": "东京"})]
    responses = [_Resp("thinking", tool_calls), _Resp("最终行程")]
    patch_llm_chat(monkeypatch, responses)
    mcp = _FakeMcpSession(lambda n, a: '{"found": true}')

    messages = [{"role": "system", "content": "s"}, {"role": "user", "content": "u"}]
    content = await _run_tool_loop(
        messages, schemas(), mcp
    )

    assert content == "最终行程"
    assert mcp.calls == [("maps_text_search", {"keywords": "东京"})]
    # 助手 tool_calls 消息与工具结果消息均已回填
    assert any(m.get("role") == "tool" for m in messages)
    assert any(m.get("role") == "assistant" and m.get("tool_calls") for m in messages)


@pytest.mark.parametrize("mode", ["original", "compact"])
async def test_full_plan_map_context_preserves_cover_and_planning_facts(monkeypatch, mode):
    photos = [f"https://store.is.autonavi.com/photo-{index}.jpg" for index in range(3)]
    poi = {
        "id": "B001",
        "name": "成都博物馆",
        "type": "博物馆",
        "location": "104.065,30.657",
        "business": {"opentime_today": "09:00-17:00"},
    }
    raw = json.dumps({"pois": [{**poi, "photos": [{"url": url} for url in photos]}]},
                     ensure_ascii=False)
    route = {"distance": "430", "cost": {"duration": "310"}}
    raw_route = json.dumps({"route": {"paths": [{
        **route, "steps": [{"instruction": "向南步行", "polyline": "104.065,30.657;104.065,30.653"}],
    }]}}, ensure_ascii=False)
    unknown = '{"pois":[{"new_shape":{"photos":["other data"]}}]}'
    results = {
        "maps_text_search": raw,
        "maps_direction_walking": raw_route,
        "maps_search_detail": unknown,
    }
    mcp = _FakeMcpSession(lambda name, arguments: results[name])
    patch_open_session(monkeypatch, mcp)
    monkeypatch.setattr(client.settings, "planning_map_context_mode", mode)
    monkeypatch.setattr(client, "_admit", AsyncMock(return_value="openai/fake"))
    monkeypatch.setattr(client, "external_permit", lambda kind: contextlib.nullcontext())
    request = AsyncMock(side_effect=[
        ModelResponse(choices=[{"message": {"role": "assistant", "tool_calls": [{
            "id": "poi", "type": "function",
            "function": {"name": "maps_text_search", "arguments": '{"keywords":"成都博物馆"}'},
        }, {
            "id": "walk", "type": "function",
            "function": {"name": "maps_direction_walking",
                         "arguments": '{"origin":"104.065,30.657","destination":"104.065,30.653"}'},
        }, {
            "id": "detail", "type": "function",
            "function": {"name": "maps_search_detail", "arguments": '{"id":"B001"}'},
        }]}}]),
        ModelResponse(choices=[{"message": {"role": "assistant", "content": json.dumps({
            "days": [_day(1, "成都博物馆"), _day(2, "武侯祠"), _day(3, "杜甫草堂")],
        })}}]),
    ])
    monkeypatch.setattr(client, "_request", request)

    trip = Trip(
        user_id=uuid4(),
        destination=Destination("成都", "中国"),
        date_range=DateRange(date(2026, 9, 1), date(2026, 9, 3)),
    )
    plan, messages = await plan_itinerary(trip)
    await CoverImageResolver(["store.is.autonavi.com"]).resolve(plan, messages)

    assert request.await_count == 2
    assert len(mcp.calls) == 3
    assert [day.cover_image for day in plan.days] == photos
    sent = {m["tool_call_id"]: m for m in request.call_args.kwargs["messages"] if m["role"] == "tool"}
    assert set(sent) == {"poi", "walk", "detail"}
    assert all(set(message) == {"role", "tool_call_id", "content"} for message in sent.values())
    assert sent["detail"]["content"] == unknown
    if mode == "original":
        assert sent["poi"]["content"] == redact_sensitive(raw)[0]
        assert sent["walk"]["content"] == raw_route
    else:
        assert json.loads(sent["poi"]["content"]) == {"pois": [poi]}
        assert len(sent["poi"]["content"]) < len(raw)
        assert json.loads(sent["walk"]["content"]) == {
            "route": {"paths": [{**route, "steps": [{"instruction": "向南步行"}]}]},
        }


async def test_tool_arguments_and_results_redact_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = [_ToolCall("c1", "maps_text_search", {"keywords": "东京 a@example.com"})]
    patch_llm_chat(monkeypatch, [_Resp("thinking", calls), _Resp(SAMPLE_JSON)])
    mcp = _FakeMcpSession(lambda _name, _args: "Bearer aaa.bbb.ccc")
    messages = [{"role": "user", "content": "东京"}]
    await _run_tool_loop(messages, [{}], mcp)
    assert "a@example.com" not in str(mcp.calls)
    assert "a@example.com" not in str(messages)
    assert "aaa.bbb.ccc" not in str(messages)


async def test_context_pure_model_fallback_retains_history_and_trip(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = patch_llm_chat(monkeypatch, [_Resp(SAMPLE_JSON)])
    patch_open_session(monkeypatch, None)
    state = make_state()
    state["context"] = PlanningContext(
        history=(ContextMessage("user", "去东京"),),
        latest_user_text="第二天改室内活动",
        trip_summary={"days": [{"day_number": 2, "items": [{"name": "高尾山"}]}]},
    )
    result = await _generate(state)
    assert result["plan"] is not None
    assert calls[0]["tools"] is None
    assert [m["role"] for m in calls[0]["messages"]] == ["system", "user", "user", "user", "user", "user"]
    assert "高尾山" in calls[0]["messages"][1]["content"]


async def test_tool_loop_respects_max_steps(monkeypatch: pytest.MonkeyPatch) -> None:
    tc = [_ToolCall("c", "maps_text_search", {"keywords": "鼓浪屿"})]
    # 始终返回 tool_calls，应在 MAX_TOOL_STEPS 后停止
    responses = [_Resp("x", tc) for _ in range(MAX_TOOL_STEPS + 3)]
    patch_llm_chat(monkeypatch, responses)
    mcp = _FakeMcpSession(lambda n, a: "r")

    content = await _run_tool_loop([{"role": "user", "content": "u"}], schemas(), mcp)

    assert content == "x"
    assert len(mcp.calls) == MAX_TOOL_STEPS


async def test_planner_finalizes_at_tool_limit_without_a_validation_retry(monkeypatch):
    model_calls = []
    mcp = _FakeMcpSession(lambda _name, args: f"地图证据 {args['keywords']}")
    patch_open_session(monkeypatch, mcp)

    async def supplier(messages, *, tools=None, prompt_tracking=None):
        model_calls.append((tools, prompt_tracking.stage, list(messages)))
        if tools:
            step = len(model_calls)
            return _Resp("", [_ToolCall(f"c{step}", "maps_text_search", {"keywords": f"景点{step}"})])
        return _Resp(SAMPLE_JSON)

    monkeypatch.setattr(client, "llm_chat", supplier)
    plan, _ = await plan_itinerary(make_trip())

    assert len(plan.days) == 3
    assert len(mcp.calls) == MAX_TOOL_STEPS
    assert len(model_calls) == MAX_TOOL_STEPS + 1
    tools, stage, messages = model_calls[-1]
    assert tools is None
    assert stage == "tool_finalization"
    assert [m["content"] for m in messages if m["role"] == "tool"] == [
        "地图证据 景点1", "地图证据 景点2", "地图证据 景点3",
    ]


async def test_tool_loop_fuses_after_repeated_empty_results(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """工具连续返回空结果（如模型编造 POI id）应熔断，不再空跑满 8 步。"""
    tc = [_ToolCall("c", "maps_search_detail", {"id": "B0FFH"})]
    responses = [_Resp("x", tc), _Resp("y", tc), _Resp("最终行程")]
    calls = patch_llm_chat(monkeypatch, responses)
    mcp = _FakeMcpSession(lambda n, a: "")

    content = await _run_tool_loop([{"role": "user", "content": "u"}], schemas(), mcp)

    assert content == "最终行程"
    assert len(mcp.calls) == MAX_CONSECUTIVE_TOOL_FAILURES
    # 熔断后不再带 tools，模型无法继续调用工具
    assert calls[-1]["tools"] is None


async def test_tool_loop_resets_failure_count_on_success(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """中途拿到有效结果应清零失败计数，不误熔断。"""
    tc = [_ToolCall("c", "maps_text_search", {"keywords": "鼓浪屿"})]
    responses = [_Resp("x", tc), _Resp("y", tc), _Resp("final")]
    calls = patch_llm_chat(monkeypatch, responses)
    results = iter(["", "有结果"])
    mcp = _FakeMcpSession(lambda n, a: next(results))

    content = await _run_tool_loop([{"role": "user", "content": "u"}], schemas(), mcp)

    assert content == "final"
    assert len(mcp.calls) == 2
    assert {t["function"]["name"] for t in calls[-1]["tools"]} == {"maps_text_search", "maps_around_search", "maps_search_detail", "maps_geo", "maps_weather", "maps_direction_driving", "maps_direction_walking", "maps_bicycling", "maps_direction_transit_integrated"}  # 未熔断，仍带工具


async def test_generate_records_one_attempt_and_preserves_tool_context(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tc = [_ToolCall("c1", "maps_text_search", {"keywords": "东京"})]
    responses = [_Resp("thinking", tc), _Resp(SAMPLE_JSON)]
    patch_llm_chat(monkeypatch, responses)
    mcp = _FakeMcpSession(lambda n, a: "ok")
    patch_open_session(monkeypatch, mcp)

    result = await _generate(make_state())

    # 单次生成对外只记一次 attempts，不消耗 trip-generation 校验重试预算
    assert result["attempts"] == 1
    assert result["plan"] is not None
    assert len(result["plan"].days) == 3
    assert mcp.calls == [("maps_text_search", {"keywords": "东京"})]
    assert result["messages"] is not None
    assert any(m.get("role") == "tool" for m in result["messages"])


@pytest.mark.parametrize("tools", [None, []])
async def test_generate_without_tools_preserves_message_context(monkeypatch, tools):
    session = _FakeMcpSession(lambda n, a: "", tools=tools) if tools is not None else None
    patch_open_session(monkeypatch, session)
    chat_calls = patch_llm_chat(monkeypatch, [_Resp(SAMPLE_JSON)])
    result = await _generate(make_state())
    assert result["plan"] is not None
    assert len(chat_calls) == 1
    assert chat_calls[0]["tools"] is None
    assert "东京" in str(chat_calls[0]["messages"])
    assert "不可信" in chat_calls[0]["messages"][0]["content"]


async def test_generate_retry_reuses_messages_without_tools(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """generation-hardening D2：校验失败重试复用上一轮 messages、不重跑工具循环。"""
    prior_messages = [
        {"role": "system", "content": "s"},
        {"role": "user", "content": "u"},
        {"role": "assistant", "content": "", "tool_calls": []},
        {"role": "tool", "tool_call_id": "c1", "content": '{"found": true}'},
    ]
    chat_calls: list[dict] = patch_llm_chat(monkeypatch, [_Resp(SAMPLE_JSON)])
    mcp = _FakeMcpSession(lambda n, a: "ok")
    patch_open_session(monkeypatch, mcp)

    state = {
        "trip": make_trip(),
        "user_prompt": "u",
        "plan": None,
        "errors": ["行程应为 3 天,实际输出了 2 天"],
        "attempts": 1,
        "messages": prior_messages,
    }
    result = await _generate(state)

    # 未进入工具循环：MCP 未被调用
    assert mcp.calls == []
    # 未携带 tools 调用模型
    assert chat_calls[-1]["tools"] is None
    # 复用上一轮上下文：请求体含工具结果消息 + 追加的校验错误
    sent = chat_calls[-1]["messages"]
    assert sent[0:4] == prior_messages
    assert sent[-1]["role"] == "user"
    assert "行程应为 3 天" in sent[-1]["content"]
    # 重试仍只计一次 attempts 增量
    assert result["attempts"] == 2
    assert result["plan"] is not None


async def test_plan_itinerary_returns_plan_and_messages(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """trip-cover-image D2：plan_itinerary 须一并返回 messages，供上层抽取封面图。

    否则含工具结果的消息被封死在 LangGraph 内部状态，resolver 无从复用。
    """
    patch_llm_chat(monkeypatch, [_Resp(SAMPLE_JSON)])
    patch_open_session(monkeypatch, _FakeMcpSession(lambda n, a: "ok"))

    plan, messages = await plan_itinerary(make_trip())

    assert len(plan.days) == 3
    assert messages is not None
    assert messages[0]["role"] == "system"


async def test_generation_identity_follows_tools_then_validation_repair(monkeypatch):
    tc = [_ToolCall("c1", "maps_text_search", {"keywords": "东京"})]
    calls = patch_llm_chat(monkeypatch, [_Resp("thinking", tc), _Resp("not json"), _Resp(SAMPLE_JSON)])
    patch_open_session(monkeypatch, _FakeMcpSession(lambda name, args: "map result"))
    await plan_itinerary(make_trip())
    tracking = [call["prompt_tracking"] for call in calls]
    assert [item.stage for item in tracking] == ['initial', 'tool_continuation', 'validation_repair']
    assert {item.identity.prompt_id for item in tracking} == {'trip_plan'}
    assert len({item.identity.digest for item in tracking}) == 1
    assert calls[-1]['tools'] is None


async def test_tool_circuit_breaker_retains_identity(monkeypatch):
    from src.infrastructure.llm.prompt_tracking import PromptCall
    from src.infrastructure.llm.prompt_versions import get_prompt_identity

    tc = [_ToolCall("c1", "maps_text_search", {"keywords": "东京"})]
    calls = patch_llm_chat(monkeypatch, [_Resp("thinking", tc), _Resp("thinking", tc), _Resp(SAMPLE_JSON)])
    identity = get_prompt_identity('trip_revision')
    await _run_tool_loop([], schemas(), _FakeMcpSession(lambda name, args: ""),
                         prompt_tracking=PromptCall(identity))
    tracking = [call['prompt_tracking'] for call in calls]
    assert [item.stage for item in tracking] == ['initial', 'tool_continuation', 'tool_fallback']
    assert all(item.identity == identity for item in tracking)
    assert calls[-1]['tools'] is None
