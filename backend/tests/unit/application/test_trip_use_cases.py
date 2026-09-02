import pytest
from datetime import date
from uuid import uuid4

from src.application.use_cases.trip_use_cases import TripUseCases
from src.domain.entities.trip import Day, Trip, TripItem, TripStatus
from src.domain.exceptions import TripNotFoundError
from src.domain.interfaces.job_queue import JobQueue
from src.domain.interfaces.status_publisher import StatusPublisher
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
        self.calls = 0

    async def generate(self, trip: Trip) -> Trip:
        self.calls += 1
        if self.fail:
            raise RuntimeError("llm down")
        trip.days = [
            Day(day_number=1, items=[TripItem(type="attraction", name="浅草寺", order=1)])
        ]
        trip.status = TripStatus.DRAFT
        return trip


class FakeJobQueue(JobQueue):
    def __init__(self):
        self.jobs: list = []

    async def enqueue_trip_generation(self, trip_id, user_id):
        self.jobs.append((trip_id, user_id))


class FakeStatusPublisher(StatusPublisher):
    def __init__(self):
        self.events: list = []

    async def publish(self, trip_id, status):
        self.events.append((trip_id, status))


def make_dest() -> Destination:
    return Destination("东京", "日本")


def make_range() -> DateRange:
    return DateRange(date(2026, 9, 1), date(2026, 9, 3))


def make_prefs() -> TravelPreferences:
    return TravelPreferences(interests=["美食"])


def make_uc(repo, planner, queue=None, events=None) -> TripUseCases:
    return TripUseCases(
        trips=repo,
        planner=planner,
        queue=queue if queue is not None else FakeJobQueue(),
        events=events if events is not None else FakeStatusPublisher(),
    )


async def test_create_trip_enqueues_and_returns_generating():
    repo = FakeTripRepository()
    planner = FakePlanner()
    queue = FakeJobQueue()
    user_id = uuid4()
    uc = make_uc(repo, planner, queue=queue)

    trip = await uc.create_trip(user_id, make_dest(), make_range(), make_prefs())

    assert trip.status == TripStatus.GENERATING
    assert trip.days == []
    assert planner.calls == 0  # 不再在请求内调用 LLM
    assert queue.jobs == [(trip.id, user_id)]
    saved = await repo.get_by_id(trip.id, user_id)
    assert saved is not None


async def test_complete_generation_success():
    repo = FakeTripRepository()
    queue = FakeJobQueue()
    events = FakeStatusPublisher()
    uc = make_uc(repo, FakePlanner(), queue=queue, events=events)
    user_id = uuid4()
    trip = await uc.create_trip(user_id, make_dest(), make_range(), make_prefs())

    await uc.complete_generation(trip.id, user_id)

    updated = await repo.get_by_id(trip.id, user_id)
    assert updated is not None
    assert updated.status == TripStatus.DRAFT
    assert len(updated.days) == 1
    assert events.events == [(trip.id, TripStatus.DRAFT)]


async def test_complete_generation_failure():
    repo = FakeTripRepository()
    events = FakeStatusPublisher()
    uc = make_uc(repo, FakePlanner(fail=True), events=events)
    user_id = uuid4()
    trip = await uc.create_trip(user_id, make_dest(), make_range(), make_prefs())

    # 不应向外抛异常
    await uc.complete_generation(trip.id, user_id)

    updated = await repo.get_by_id(trip.id, user_id)
    assert updated is not None
    assert updated.status == TripStatus.FAILED
    assert events.events == [(trip.id, TripStatus.FAILED)]


async def test_complete_generation_skips_non_generating():
    repo = FakeTripRepository()
    planner = FakePlanner()
    events = FakeStatusPublisher()
    uc = make_uc(repo, planner, events=events)
    user_id = uuid4()
    trip = await uc.create_trip(user_id, make_dest(), make_range(), make_prefs())
    await uc.complete_generation(trip.id, user_id)  # 已完成 → draft
    planner.calls = 0
    events.events.clear()

    await uc.complete_generation(trip.id, user_id)  # 幂等：不再生成

    assert planner.calls == 0
    assert events.events == []


async def test_complete_generation_missing_trip_is_noop():
    repo = FakeTripRepository()
    planner = FakePlanner()
    events = FakeStatusPublisher()
    uc = make_uc(repo, planner, events=events)

    await uc.complete_generation(uuid4(), uuid4())

    assert planner.calls == 0
    assert events.events == []


async def test_list_and_get_trip():
    repo = FakeTripRepository()
    uc = make_uc(repo, FakePlanner())
    user_id = uuid4()
    created = await uc.create_trip(user_id, make_dest(), make_range(), make_prefs())

    assert len(await uc.list_trips(user_id)) == 1
    got = await uc.get_trip(created.id, user_id)
    assert got.id == created.id


async def test_get_missing_trip_raises():
    uc = make_uc(FakeTripRepository(), FakePlanner())
    with pytest.raises(TripNotFoundError):
        await uc.get_trip(uuid4(), uuid4())


async def test_update_trip():
    repo = FakeTripRepository()
    uc = make_uc(repo, FakePlanner())
    user_id = uuid4()
    created = await uc.create_trip(user_id, make_dest(), make_range(), make_prefs())
    created.status = TripStatus.CONFIRMED

    updated = await uc.update_trip(created)

    assert updated.status == TripStatus.CONFIRMED


async def test_delete_trip():
    repo = FakeTripRepository()
    uc = make_uc(repo, FakePlanner())
    user_id = uuid4()
    created = await uc.create_trip(user_id, make_dest(), make_range(), make_prefs())

    await uc.delete_trip(created.id, user_id)
    with pytest.raises(TripNotFoundError):
        await uc.get_trip(created.id, user_id)
