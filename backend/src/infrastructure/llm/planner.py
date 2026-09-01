from datetime import date, time

from src.domain.entities.trip import Day, Trip, TripItem, TripStatus
from src.domain.services.itinerary_planner import ItineraryPlanner
from src.domain.value_objects.time_slot import TimeSlot
from src.infrastructure.llm.graph import plan_itinerary
from src.infrastructure.llm.schemas import DayPlan, ItemPlan


def _parse_time(raw: str | None) -> time | None:
    if not raw:
        return None
    try:
        return time.fromisoformat(raw)
    except ValueError:
        return None


def _parse_date(raw: str | None) -> date | None:
    if not raw:
        return None
    try:
        return date.fromisoformat(raw)
    except ValueError:
        return None


def _to_item(raw: ItemPlan, order: int) -> TripItem:
    start, end = _parse_time(raw.start_time), _parse_time(raw.end_time)
    return TripItem(
        type=raw.type,
        name=raw.name,
        description=raw.description,
        location=raw.location,
        time_slot=TimeSlot(start=start, end=end) if start and end else None,
        order=order,
    )


def _to_day(raw: DayPlan, day_number: int) -> Day:
    return Day(
        day_number=day_number,
        date=_parse_date(raw.date),
        items=[_to_item(item, idx) for idx, item in enumerate(raw.items, 1)],
    )


class LiteLLMItineraryPlanner(ItineraryPlanner):
    async def generate(self, trip: Trip) -> Trip:
        try:
            plan = await plan_itinerary(trip)
        except Exception:
            trip.status = TripStatus.FAILED
            raise

        trip.days = [_to_day(day, idx) for idx, day in enumerate(plan.days, 1)]
        trip.status = TripStatus.DRAFT
        return trip
