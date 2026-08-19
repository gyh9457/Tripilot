import pytest
from datetime import date
from uuid import uuid4

from src.domain.entities.trip import Trip, TripStatus
from src.domain.value_objects.date_range import DateRange
from src.domain.value_objects.destination import Destination
from src.infrastructure.llm.planner import LiteLLMItineraryPlanner

SAMPLE_JSON = """{
  "days": [
    {
      "day_number": 1,
      "date": "2026-09-01",
      "items": [
        {"type": "attraction", "name": "浅草寺", "description": "古寺",
         "location": {"lat": 35.7148, "lng": 139.7967},
         "start_time": "09:00", "end_time": "11:00"}
      ]
    }
  ]
}"""

VALID_JSON_NO_DAYS = """{"summary": "a great trip"}"""


def make_trip() -> Trip:
    return Trip(
        user_id=uuid4(),
        destination=Destination("东京", "日本"),
        date_range=DateRange(date(2026, 9, 1), date(2026, 9, 3)),
    )


async def test_generate_parses_llm_output(monkeypatch):
    from src.infrastructure import llm  # noqa: F401
    import src.infrastructure.llm.planner as planner_module

    async def fake_complete(system_prompt, user_prompt, *, model=None):
        return SAMPLE_JSON

    monkeypatch.setattr(planner_module, "llm_complete", fake_complete)

    trip = make_trip()
    result = await LiteLLMItineraryPlanner().generate(trip)

    assert result.status == TripStatus.DRAFT
    assert len(result.days) == 1
    assert result.days[0].date == date(2026, 9, 1)
    item = result.days[0].items[0]
    assert item.name == "浅草寺"
    assert item.time_slot.start.hour == 9
    assert item.location["lat"] == 35.7148


async def test_generate_retries_on_bad_json(monkeypatch):
    import src.infrastructure.llm.planner as planner_module

    calls = {"n": 0}

    async def flaky_complete(system_prompt, user_prompt, *, model=None):
        calls["n"] += 1
        if calls["n"] == 1:
            return "not json at all"
        return SAMPLE_JSON

    monkeypatch.setattr(planner_module, "llm_complete", flaky_complete)

    result = await LiteLLMItineraryPlanner().generate(make_trip())
    assert len(result.days) == 1
    assert calls["n"] == 2


async def test_generate_retries_on_missing_days_key(monkeypatch):
    """Retry once when JSON is valid but missing the 'days' key."""
    import src.infrastructure.llm.planner as planner_module

    calls = {"n": 0}

    async def flaky_complete(system_prompt, user_prompt, *, model=None):
        calls["n"] += 1
        if calls["n"] == 1:
            return VALID_JSON_NO_DAYS
        return SAMPLE_JSON

    monkeypatch.setattr(planner_module, "llm_complete", flaky_complete)

    result = await LiteLLMItineraryPlanner().generate(make_trip())
    assert len(result.days) == 1
    assert calls["n"] == 2


async def test_generate_raises_when_json_always_bad(monkeypatch):
    import src.infrastructure.llm.planner as planner_module

    async def bad_complete(system_prompt, user_prompt, *, model=None):
        return "still not json"

    monkeypatch.setattr(planner_module, "llm_complete", bad_complete)

    trip = make_trip()
    with pytest.raises(Exception):
        await LiteLLMItineraryPlanner().generate(trip)
    assert trip.status == TripStatus.FAILED


async def test_generate_fails_on_permanent_missing_days(monkeypatch):
    """Both attempts return valid JSON without 'days' — status FAILED + re-raise."""
    import src.infrastructure.llm.planner as planner_module

    async def bad_complete(system_prompt, user_prompt, *, model=None):
        return VALID_JSON_NO_DAYS

    monkeypatch.setattr(planner_module, "llm_complete", bad_complete)

    trip = make_trip()
    with pytest.raises(Exception):
        await LiteLLMItineraryPlanner().generate(trip)
    assert trip.status == TripStatus.FAILED