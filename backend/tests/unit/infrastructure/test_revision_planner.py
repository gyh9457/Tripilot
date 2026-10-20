import json
from contextlib import asynccontextmanager
from datetime import date, time
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from litellm import ModelResponse

from src.domain.entities.trip import Day, Trip, TripItem, TripStatus
from src.domain.value_objects.date_range import DateRange
from src.domain.value_objects.destination import Destination
from src.domain.value_objects.time_slot import TimeSlot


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
