import json
from datetime import date, time

from src.domain.entities.trip import Day, Trip, TripItem, TripStatus
from src.domain.services.itinerary_planner import ItineraryPlanner
from src.domain.value_objects.time_slot import TimeSlot
from src.infrastructure.llm.client import llm_complete
from src.infrastructure.llm.prompts import SYSTEM_PROMPT, build_user_prompt

_RETRY_SUFFIX = "\n\n请务必只输出一个合法 JSON 对象。"


def _parse_time(raw: str) -> time | None:
    try:
        return time.fromisoformat(raw)
    except (ValueError, TypeError):
        return None


def _parse_date(raw: str) -> date | None:
    try:
        return date.fromisoformat(raw)
    except (ValueError, TypeError):
        return None


def _parse_item(raw: dict, order: int) -> TripItem:
    start_raw = raw.get("start_time")
    end_raw = raw.get("end_time")
    ts = None
    if start_raw and end_raw:
        start, end = _parse_time(start_raw), _parse_time(end_raw)
        if start and end:
            ts = TimeSlot(start=start, end=end)
    return TripItem(
        type=raw.get("type", "activity"),
        name=raw.get("name", ""),
        description=raw.get("description", ""),
        location=raw.get("location"),
        time_slot=ts,
        order=order,
    )


def _parse_day(raw: dict, day_number: int) -> Day:
    items = [_parse_item(it, idx) for idx, it in enumerate(raw.get("items", []), 1)]
    return Day(
        day_number=day_number,
        date=_parse_date(raw.get("date", "")),
        items=items,
    )


class LiteLLMItineraryPlanner(ItineraryPlanner):
    async def generate(self, trip: Trip) -> Trip:
        user_prompt = build_user_prompt(trip)
        raw = await llm_complete(SYSTEM_PROMPT, user_prompt)
        try:
            data = json.loads(raw)
            trip.days = [_parse_day(d, idx) for idx, d in enumerate(data["days"], 1)]
        except Exception:
            # Retry once on any parse or structure failure
            raw = await llm_complete(SYSTEM_PROMPT, user_prompt + _RETRY_SUFFIX)
            try:
                data = json.loads(raw)
                trip.days = [_parse_day(d, idx) for idx, d in enumerate(data["days"], 1)]
            except Exception:
                trip.status = TripStatus.FAILED
                raise

        trip.status = TripStatus.DRAFT
        return trip