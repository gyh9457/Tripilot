import contextlib
import json
from datetime import date
from uuid import uuid4

import pytest

from src.domain.entities.trip import Trip, TripStatus
from src.domain.value_objects.date_range import DateRange
from src.domain.value_objects.destination import Destination
from src.infrastructure.llm import client, mcp_bridge
from src.infrastructure.llm.graph import ItineraryPlanError
from src.infrastructure.llm.planner import LiteLLMItineraryPlanner

VALID_JSON_NO_DAYS = """{"summary": "a great trip"}"""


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

ONE_DAY_JSON = json.dumps({"days": [_day(1, "浅草寺")]}, ensure_ascii=False)


def make_trip() -> Trip:
    return Trip(
        user_id=uuid4(),
        destination=Destination("东京", "日本"),
        date_range=DateRange(date(2026, 9, 1), date(2026, 9, 3)),
    )


def patch_llm(monkeypatch, *responses: str) -> list[str]:
    """替换 llm_complete,按序返回 responses(最后一次会重复),并记录收到的 user prompt。

    同时禁用高德 MCP 桥接层（纯模型路径），避免测试环境触网。
    """
    prompts: list[str] = []

    async def fake_complete(system_prompt, user_prompt, *, model=None, prompt_tracking=None):
        prompts.append(user_prompt)
        return responses[min(len(prompts) - 1, len(responses) - 1)]

    async def fake_chat(messages, *, tools=None, model=None, prompt_tracking=None):
        prompts.append(messages[-1]["content"])
        content = responses[min(len(prompts) - 1, len(responses) - 1)]
        message = type("Msg", (), {"content": content, "tool_calls": []})()
        choice = type("Choice", (), {"message": message})()
        return type("Resp", (), {"choices": [choice]})()

    monkeypatch.setattr(client, "llm_complete", fake_complete)
    monkeypatch.setattr(client, "llm_chat", fake_chat)

    # 让 open_session 返回 None（无可用会话），_generate 就会走纯模型路径，避免触网。
    # 注意入口是 open_session 而非 list_tools：工具调用与 schema 拉取都在会话内进行。
    @contextlib.asynccontextmanager
    async def fake_open_session():
        yield None

    monkeypatch.setattr(mcp_bridge.amap_bridge, "open_session", fake_open_session)
    return prompts


async def test_generate_parses_llm_output(monkeypatch):
    prompts = patch_llm(monkeypatch, SAMPLE_JSON)

    trip = make_trip()
    result = await LiteLLMItineraryPlanner().generate(trip)

    # planner 不再设 status（由 use case 控制）；planner 默认入参态 = PLANNING。
    assert result.status == TripStatus.PLANNING
    assert len(prompts) == 1
    assert len(result.days) == 3
    assert result.days[0].date == date(2026, 9, 1)
    item = result.days[0].items[0]
    assert item.name == "浅草寺"
    assert item.time_slot is not None and item.time_slot.start.hour == 9
    assert item.location is not None and item.location["lat"] == 35.7148


async def test_generate_retries_on_bad_json(monkeypatch):
    prompts = patch_llm(monkeypatch, "not json at all", SAMPLE_JSON)

    result = await LiteLLMItineraryPlanner().generate(make_trip())

    assert len(result.days) == 3
    assert len(prompts) == 2


async def test_generate_retries_on_missing_days_key(monkeypatch):
    """Retry once when JSON is valid but missing the 'days' key."""
    prompts = patch_llm(monkeypatch, VALID_JSON_NO_DAYS, SAMPLE_JSON)

    result = await LiteLLMItineraryPlanner().generate(make_trip())

    assert len(result.days) == 3
    assert len(prompts) == 2


async def test_generate_raises_when_json_always_bad(monkeypatch):
    patch_llm(monkeypatch, "still not json")

    trip = make_trip()
    with pytest.raises(Exception):
        await LiteLLMItineraryPlanner().generate(trip)
    # planner 失败不翻 status（已废弃 FAILED）；失败回流交给 use case 写消息。
    assert trip.status == TripStatus.PLANNING


async def test_generate_fails_on_permanent_missing_days(monkeypatch):
    """Both attempts return valid JSON without 'days' — re-raise, status 保持不变。"""
    patch_llm(monkeypatch, VALID_JSON_NO_DAYS)

    trip = make_trip()
    with pytest.raises(Exception):
        await LiteLLMItineraryPlanner().generate(trip)
    assert trip.status == TripStatus.PLANNING


async def test_generate_retries_on_day_count_mismatch(monkeypatch):
    """结构上合法但天数与日期区间不符时,也要重试而不是照单全收。"""
    prompts = patch_llm(monkeypatch, ONE_DAY_JSON, SAMPLE_JSON)

    result = await LiteLLMItineraryPlanner().generate(make_trip())

    assert len(result.days) == 3
    assert len(prompts) == 2


async def test_retry_prompt_includes_validation_errors(monkeypatch):
    """重试时把上一次的具体错误原因回传给模型,而不是只重复「请输出合法 JSON」。"""
    prompts = patch_llm(monkeypatch, ONE_DAY_JSON, SAMPLE_JSON)

    await LiteLLMItineraryPlanner().generate(make_trip())

    assert "实际输出了 1 天" in prompts[1]


async def test_generate_fails_when_day_count_never_matches(monkeypatch):
    patch_llm(monkeypatch, ONE_DAY_JSON)

    trip = make_trip()
    with pytest.raises(ItineraryPlanError) as exc_info:
        await LiteLLMItineraryPlanner().generate(trip)

    assert trip.status == TripStatus.PLANNING
    assert any("1 天" in message for message in exc_info.value.errors)


def _three_day_json(first_cover: str | None) -> str:
    days = [_day(1, "浅草寺"), _day(2, "晴空塔"), _day(3, "上野公园")]
    if first_cover is not None:
        days[0]["cover_image"] = first_cover
    return json.dumps({"days": days}, ensure_ascii=False)


async def test_generate_threads_whitelisted_cover_image(monkeypatch):
    """trip-cover-image：DayPlan.cover_image 经 _to_day 透传到领域 Day。"""
    patch_llm(monkeypatch, _three_day_json("https://store.is.autonavi.com/showpic/abc"))

    result = await LiteLLMItineraryPlanner().generate(make_trip())

    assert result.days[0].cover_image == "https://store.is.autonavi.com/showpic/abc"


async def test_generate_drops_non_whitelisted_cover_image(monkeypatch):
    """非白名单地址应被 resolver 丢弃，避免加载非法外链。"""
    patch_llm(monkeypatch, _three_day_json("https://evil.example.com/x.jpg"))

    result = await LiteLLMItineraryPlanner().generate(make_trip())

    assert result.days[0].cover_image is None


async def test_generation_previews_a_complete_day_before_model_finishes(monkeypatch, trace_recorder):
    from unittest.mock import AsyncMock

    from litellm import ModelResponseStream

    from src.infrastructure.llm.plan_preview import plan_preview

    tracer, exporter = trace_recorder
    monkeypatch.setattr(client, "tracer", tracer)

    @contextlib.asynccontextmanager
    async def permit(_):
        yield

    @contextlib.asynccontextmanager
    async def no_map():
        yield None

    publish = AsyncMock()
    original = _day(1, "浅草寺")
    repaired = _day(1, "明治神宫")
    calls = 0

    async def supplier(**kwargs):
        nonlocal calls
        assert kwargs["stream"]
        calls += 1
        first = original if calls == 1 else repaired
        remainder = "]}" if calls == 1 else "," + ",".join(
            json.dumps(day) for day in [_day(2, "晴空塔"), _day(3, "上野公园")]
        ) + "]}"

        async def chunks():
            before = publish.await_count
            day_json = json.dumps(first)
            yield ModelResponseStream(model="test", choices=[
                {"index": 0, "delta": {"content": " ", "reasoning_content": "PRIVATE_REASONING"}}])
            yield ModelResponseStream(model="test", choices=[
                {"index": 0, "delta": {"content": '{"days":[' + day_json[:-1]}}])
            assert publish.await_count == before
            yield ModelResponseStream(model="test", choices=[
                {"index": 0, "delta": {"content": day_json[-1:]}}])
            assert publish.await_args.args[0][0]["items"][0]["name"] == first["items"][0]["name"]
            assert len(publish.await_args.args[0]) == 1
            yield ModelResponseStream(model="test", choices=[
                {"index": 0, "delta": {"content": remainder}, "finish_reason": "stop"}])

        return chunks()

    monkeypatch.setattr(client, "_admit", AsyncMock(return_value="test"))
    monkeypatch.setattr(client, "external_permit", permit)
    monkeypatch.setattr(client, "_request", supplier)
    monkeypatch.setattr(mcp_bridge.amap_bridge, "open_session", no_map)

    with plan_preview(publish):
        trip = await LiteLLMItineraryPlanner().generate(make_trip())

    assert calls == 2
    assert [day.items[0].name for day in trip.days] == ["明治神宫", "晴空塔", "上野公园"]
    spans = exporter.get_finished_spans()
    assert len(spans) == 2
    for span in spans:
        events = [event for event in span.events if event.name.startswith("planning.stream.")]
        assert [event.name for event in events] == [
            "planning.stream.request_started",
            "planning.stream.first_content",
            "planning.stream.first_candidate_ready",
            "planning.stream.ended",
        ]
        assert dict(events[2].attributes) == {"kind": "day"}
        assert [event.timestamp for event in events] == sorted(event.timestamp for event in events)
        rendered = span.to_json()
        assert "PRIVATE_REASONING" not in rendered
        assert "浅草寺" not in rendered
        assert "明治神宫" not in rendered
