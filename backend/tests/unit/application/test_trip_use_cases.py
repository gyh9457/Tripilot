import pytest
from datetime import date
from uuid import uuid4

from src.application.use_cases.trip_use_cases import TripUseCases
from src.domain.entities.trip import Day, Trip, TripItem, TripStatus
from src.domain.exceptions import TripNotFoundError
from src.domain.interfaces.trip_repository import TripRepository
from src.domain.services.itinerary_planner import ItineraryPlanner
from src.domain.value_objects.date_range import DateRange
from src.domain.value_objects.destination import Destination
from src.domain.value_objects.preferences import TravelPreferences


class FakeTripRepository(TripRepository):
    def __init__(self):
        self._trips: dict = {}

    async def save(self, trip: Trip) -> Trip:
        self._trips[(trip.id, trip.user_id)] = trip
        return trip

    async def get_by_id(self, trip_id, user_id):
        return self._trips.get((trip_id, user_id))

    async def list_by_user(self, user_id):
        return [t for (tid, uid), t in self._trips.items() if uid == user_id]

    async def update(self, trip: Trip) -> Trip:
        if (trip.id, trip.user_id) not in self._trips:
            raise TripNotFoundError("trip not found")
        self._trips[(trip.id, trip.user_id)] = trip
        return trip

    async def delete(self, trip_id, user_id):
        if (trip_id, user_id) not in self._trips:
            raise TripNotFoundError("trip not found")
        del self._trips[(trip_id, user_id)]


class FakePlanner(ItineraryPlanner):
    def __init__(self, fail: bool = False):
        self.fail = fail

    async def generate(self, trip: Trip) -> Trip:
        if self.fail:
            raise RuntimeError("llm down")
        trip.days = [
            Day(day_number=1, items=[TripItem(type="attraction", name="浅草寺", order=1)])
        ]
        trip.status = TripStatus.DRAFT
        return trip


def make_dest() -> Destination:
    return Destination("东京", "日本")


def make_range() -> DateRange:
    return DateRange(date(2026, 9, 1), date(2026, 9, 3))


def make_prefs() -> TravelPreferences:
    return TravelPreferences(interests=["美食"])


async def test_create_trip_generates_and_saves():
    repo = FakeTripRepository()
    planner = FakePlanner()
    uc = TripUseCases(trips=repo, planner=planner)

    trip = await uc.create_trip(uuid4(), make_dest(), make_range(), make_prefs())

    assert trip.status == TripStatus.DRAFT
    assert len(trip.days) == 1
    assert trip.days[0].items[0].name == "浅草寺"
    # 已持久化
    assert repo.get_by_id is not None
    saved = await repo.get_by_id(trip.id, trip.user_id)
    assert saved is not None


async def test_create_trip_sets_failed_when_llm_fails():
    repo = FakeTripRepository()
    uc = TripUseCases(trips=repo, planner=FakePlanner(fail=True))

    with pytest.raises(RuntimeError):
        await uc.create_trip(uuid4(), make_dest(), make_range(), make_prefs())

    trip = await repo.get_by_id(list(repo._trips.keys())[0][0], list(repo._trips.keys())[0][1])
    assert trip.status == TripStatus.FAILED


async def test_list_and_get_trip():
    repo = FakeTripRepository()
    uc = TripUseCases(trips=repo, planner=FakePlanner())
    user_id = uuid4()
    created = await uc.create_trip(user_id, make_dest(), make_range(), make_prefs())

    assert len(await uc.list_trips(user_id)) == 1
    got = await uc.get_trip(created.id, user_id)
    assert got.id == created.id


async def test_get_missing_trip_raises():
    uc = TripUseCases(trips=FakeTripRepository(), planner=FakePlanner())
    with pytest.raises(TripNotFoundError):
        await uc.get_trip(uuid4(), uuid4())


async def test_update_trip():
    repo = FakeTripRepository()
    uc = TripUseCases(trips=repo, planner=FakePlanner())
    user_id = uuid4()
    created = await uc.create_trip(user_id, make_dest(), make_range(), make_prefs())
    created.status = TripStatus.CONFIRMED

    updated = await uc.update_trip(created)

    assert updated.status == TripStatus.CONFIRMED


async def test_delete_trip():
    repo = FakeTripRepository()
    uc = TripUseCases(trips=repo, planner=FakePlanner())
    user_id = uuid4()
    created = await uc.create_trip(user_id, make_dest(), make_range(), make_prefs())

    await uc.delete_trip(created.id, user_id)
    with pytest.raises(TripNotFoundError):
        await uc.get_trip(created.id, user_id)