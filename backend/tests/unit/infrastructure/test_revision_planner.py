import json
from contextlib import asynccontextmanager, nullcontext
from dataclasses import replace
from datetime import date, time
from types import SimpleNamespace
from typing import cast
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from litellm import ModelResponse
from mcp import ClientSession

from src.domain.entities.trip import Day, Trip, TripItem, TripStatus
from src.domain.value_objects.date_range import DateRange
from src.domain.value_objects.destination import Destination
from src.domain.value_objects.time_slot import TimeSlot
from tests.map_tools import TOOLS


def baseline():
    return Trip(
        uuid4(),
        Destination("厦门", "中国"),
        DateRange(date(2099, 5, 1), date(2099, 5, 1)),
        status=TripStatus.GENERATED,
        days=[
            Day(
                day_number=1,
                items=[
                    TripItem(name="公园", time_slot=TimeSlot(time(14), time(16)), order=1),
                    TripItem(type="hotel", name="酒店", order=2),
                ],
            )
        ],
    )


def response(content):
    return ModelResponse(choices=[{"message": {"role": "assistant", "content": content}}])


@pytest.mark.asyncio
async def test_partial_planner_repairs_only_items_without_repeating_tool_loop(monkeypatch):
    from src.domain.services.itinerary_revision import resolve_revision
    from src.infrastructure.llm import revision_planner

    trip = baseline()
    scope = resolve_revision(trip, "第一天下午换成咖啡馆").scope
    candidate = {
        "items": [
            {
                "replaces_item_id": str(trip.days[0].items[0].id),
                "name": "咖啡馆",
                "start_time": "14:00",
                "end_time": "16:00",
            }
        ]
    }
    chat = AsyncMock(side_effect=[response('{"days": []}'), response(json.dumps(candidate))])
    monkeypatch.setattr(revision_planner.client, "llm_chat", chat)

    @asynccontextmanager
    async def unavailable():
        yield None

    monkeypatch.setattr(revision_planner.amap_bridge, "open_session", unavailable)
    result = await revision_planner.generate_revision(trip, {"scope": scope.to_dict()})
    assert result.trip.days[0].items[0].name == "咖啡馆"
    assert trip.days[0].items[0].name == "公园"
    assert chat.await_count == 2
    assert all(not call.kwargs.get("tools") for call in chat.call_args_list)


@pytest.mark.asyncio
async def test_strict_indoor_planner_does_not_accept_model_claim_without_tool_evidence(monkeypatch):
    from src.domain.services.itinerary_revision import RevisionValidationError, resolve_revision
    from src.infrastructure.llm import revision_planner

    trip = baseline()
    scope = resolve_revision(trip, "第一天下午换成室内活动").scope
    raw = json.dumps({"items": [{"name": "博物馆", "start_time": "14:00", "end_time": "16:00"}]})
    monkeypatch.setattr(revision_planner.client, "llm_chat", AsyncMock(return_value=response(raw)))

    @asynccontextmanager
    async def unavailable():
        yield None

    monkeypatch.setattr(revision_planner.amap_bridge, "open_session", unavailable)
    with pytest.raises(RevisionValidationError):
        await revision_planner.generate_revision(trip, {"scope": scope.to_dict()})
    assert trip.days[0].items[0].name == "公园"


@pytest.mark.parametrize("mode", ["original", "compact"])
async def test_indoor_revision_uses_complete_map_evidence_in_both_modes(monkeypatch, mode):
    from src.domain.services.itinerary_revision import resolve_revision
    from src.infrastructure.llm import client, mcp_bridge, revision_planner

    trip = baseline()
    trip.current_version_id = uuid4()
    scope = resolve_revision(trip, "第一天下午换成室内活动").scope
    poi = {"id": "B001", "name": "厦门博物馆", "type": "博物馆", "location": "118.089,24.479"}
    other_pois = [
        {"id": f"B{number:03d}", "name": f"场馆{number}", "type": "艺术馆", "location": "118.09,24.48",
         "address": "福建省厦门市思明区体育路街道文化艺术中心北门附近", "business": {"opentime_today": "09:00-17:00"}}
        for number in range(2, 42)
    ]
    raw = json.dumps({"pois": [{
        "photos": [{"url": "https://store.is.autonavi.com/" + "a" * 4100}],
        **poi,
    }, *other_pois]}, ensure_ascii=False)
    transport = SimpleNamespace(
        list_tools=AsyncMock(return_value=SimpleNamespace(tools=[
            SimpleNamespace(name=tool["name"], description=tool["description"],
                            input_schema=tool["inputSchema"])
            for tool in TOOLS if tool["name"] == "maps_text_search"
        ])),
        call_tool=AsyncMock(return_value=SimpleNamespace(
            is_error=False, content=[SimpleNamespace(type="text", text=raw)],
        )),
    )

    @asynccontextmanager
    async def open_session():
        yield mcp_bridge.McpSession(cast(ClientSession, transport), mcp_bridge._SchemaCache())

    monkeypatch.setattr(revision_planner.amap_bridge, "open_session", open_session)
    monkeypatch.setattr(mcp_bridge._RATE_LIMITER, "acquire", AsyncMock())
    monkeypatch.setattr(client.settings, "planning_map_context_mode", mode)
    monkeypatch.setattr(client, "_admit", AsyncMock(return_value="openai/fake"))
    monkeypatch.setattr(client, "external_permit", lambda kind: nullcontext())
    request = AsyncMock(side_effect=[
        ModelResponse(choices=[{"message": {"role": "assistant", "tool_calls": [{
            "id": "museum", "type": "function",
            "function": {"name": "maps_text_search", "arguments": '{"keywords":"博物馆","city":"厦门"}'},
        }]}}]),
        response(json.dumps({"items": [{
            "replaces_item_id": str(trip.days[0].items[0].id),
            "name": poi["name"], "location": {"poi_id": "B001", "lng": 118.089, "lat": 24.479},
            "start_time": "14:00", "end_time": "16:00",
        }]})),
    ])
    monkeypatch.setattr(client, "_request", request)

    result = await revision_planner.generate_revision(trip, {"scope": scope.to_dict()})

    assert transport.call_tool.await_count == 1
    assert request.await_count == 2
    assert result.indoor_evidence["B001"] == {
        "source": "amap", "categories": ["museum"], "location": {"lng": 118.089, "lat": 24.479},
    }
    assert result.trip.days[0].items[0].name == poi["name"]
    assert result.trip.days[0].items[1].id == trip.days[0].items[1].id
    assert result.trip.current_version_id == trip.current_version_id
    assert trip.days[0].items[0].name == "公园"
    tool = next(m for m in request.call_args.kwargs["messages"] if m["role"] == "tool")
    assert set(tool) == {"role", "tool_call_id", "content"}
    if mode == "original":
        assert poi["name"] not in tool["content"]
    else:
        assert 4000 < len(tool["content"]) < len(raw)
        assert json.loads(tool["content"]) == {"pois": [poi, *other_pois]}


def test_indoor_evidence_comes_only_from_supported_structured_place_results():
    from src.infrastructure.llm.revision_planner import collect_indoor_evidence

    evidence = collect_indoor_evidence(
        "maps_text_search",
        json.dumps(
            {
                "pois": [
                    {
                        "name": "厦门博物馆",
                        "type": "科教文化服务;博物馆",
                        "location": "118.11,24.47",
                    },
                    {"name": "海边公园", "type": "风景名胜;公园广场"},
                ]
            }
        ),
    )
    assert evidence["厦门博物馆"]["categories"] == ["museum"]
    assert evidence["海边公园"]["categories"] == ["unknown"]
    assert collect_indoor_evidence("unknown_tool", '{"name":"博物馆","indoor":true}') == {}


def test_revision_location_schema_exposes_domain_identity_fields_and_rejects_provider_shape():
    from pydantic import ValidationError

    from src.infrastructure.llm.revision_planner import RevisionPlan

    schema = RevisionPlan.model_json_schema()
    location = schema["$defs"]["RevisionLocation"]
    assert set(location["properties"]) == {"name", "address", "lat", "lng", "poi_id"}
    assert location["additionalProperties"] is False
    with pytest.raises(ValidationError):
        RevisionPlan.model_validate({"items": [{"name": "合成展厅", "location": {
            "id": "EVALMUSEUM1", "location": "118.11,24.47",
        }}]})


@pytest.mark.parametrize(
    ("candidate_identity", "category", "coordinates", "indoor", "accepted"),
    [
        ("name", "科教文化服务;博物馆", "118.11,24.47", True, True),
        ("poi_id", "科教文化服务;博物馆", "118.11,24.47", True, True),
        ("different_name", "科教文化服务;博物馆", "118.11,24.47", True, False),
        ("different_id", "科教文化服务;博物馆", "118.11,24.47", True, False),
        ("name", "科教文化服务;博物馆", "118.12,24.47", True, False),
        ("name", "博物馆;公园", "118.11,24.47", True, False),
        ("name", "其他", "118.11,24.47", True, False),
        ("name", None, "118.11,24.47", True, False),
        ("different_name", None, "118.11,24.47", False, True),
    ],
)
def test_fake_poi_identity_and_indoor_validation_matrix(
    candidate_identity, category, coordinates, indoor, accepted
):
    from src.domain.services.itinerary_revision import (
        RevisionValidationError,
        merge_revision,
        resolve_revision,
        snapshot_trip,
    )
    from src.infrastructure.llm.revision_planner import collect_indoor_evidence

    trip = baseline()
    before = snapshot_trip(trip)
    scope = resolve_revision(
        trip, "第一天下午换成室内活动" if indoor else "第一天下午换成咖啡馆"
    ).scope
    poi = {"id": "EVALMUSEUM1", "name": "厦门合成室内展厅", "location": "118.11,24.47"}
    if category is not None:
        poi["type"] = category
    evidence = collect_indoor_evidence("maps_text_search", json.dumps({"pois": [poi]}))
    lng, lat = map(float, coordinates.split(","))
    location = {"lat": lat, "lng": lng}
    if candidate_identity == "poi_id":
        location["poi_id"] = "EVALMUSEUM1"
    elif candidate_identity == "different_id":
        location.update(poi_id="OTHER", name=poi["name"])
    else:
        location["name"] = "另一个展厅" if candidate_identity == "different_name" else poi["name"]
    candidates = [{"replaces_item_id": str(trip.days[0].items[0].id),
                   "type": "attraction", "name": poi["name"], "location": location,
                   "start_time": "14:00", "end_time": "16:00"}]
    if accepted:
        merged = merge_revision(trip, scope, candidates, indoor_evidence=evidence)
        assert merged.trip.days[0].items[0].name == poi["name"]
        hotel = merged.trip.days[0].items[1]
        assert replace(hotel, order=trip.days[0].items[1].order) == trip.days[0].items[1]
    else:
        with pytest.raises(RevisionValidationError):
            merge_revision(trip, scope, candidates, indoor_evidence=evidence)
    assert snapshot_trip(trip) == before


async def test_partial_planner_previews_only_candidates_inside_revision_scope(monkeypatch, trace_recorder):
    from litellm import ModelResponseStream

    from src.domain.services.itinerary_revision import resolve_revision
    from src.infrastructure.llm import client, revision_planner
    from src.infrastructure.llm.plan_preview import plan_preview

    @asynccontextmanager
    async def permit(_):
        yield

    @asynccontextmanager
    async def no_map():
        yield None

    trip = baseline()
    scope = resolve_revision(trip, "第一天下午换成咖啡馆").scope
    assert scope is not None
    publish = AsyncMock()
    tracer, exporter = trace_recorder
    monkeypatch.setattr(client, "tracer", tracer)

    async def supplier(**kwargs):
        assert kwargs["stream"]
        item = next(candidates)

        async def chunks():
            yield ModelResponseStream(model="test", choices=[{"index": 0, "delta": {
                "content": '{"items":[' + json.dumps(item),
            }}])
            if item["name"] == "咖啡馆":
                assert publish.await_args.args[0] == [{
                    "day_number": 1, "items": [item],
                }]
            else:
                publish.assert_not_awaited()
            yield ModelResponseStream(model="test", choices=[{"index": 0,
                "delta": {"content": "]}"}, "finish_reason": "stop",
            }])

        return chunks()

    candidates = iter([
        {"name": "早茶", "start_time": "09:00", "end_time": "10:00"},
        {"name": "咖啡馆", "start_time": "14:00", "end_time": "16:00"},
    ])
    monkeypatch.setattr(client, "_admit", AsyncMock(return_value="test"))
    monkeypatch.setattr(client, "_request", supplier)
    monkeypatch.setattr(client, "external_permit", permit)
    monkeypatch.setattr(revision_planner.amap_bridge, "open_session", no_map)

    with plan_preview(publish, scope.to_dict()):
        result = await revision_planner.generate_revision(trip, {"scope": scope.to_dict()})

    assert result.trip.days[0].items[0].name == "咖啡馆"
    assert trip.days[0].items[0].name == "公园"
    [candidate] = [
        event for span in exporter.get_finished_spans() for event in span.events
        if event.name == "planning.stream.first_candidate_ready"
    ]
    assert dict(candidate.attributes) == {"kind": "revision_item"}
