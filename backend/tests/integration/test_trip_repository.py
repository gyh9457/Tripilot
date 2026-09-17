from datetime import date, time
from uuid import UUID, uuid4

import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.domain.entities.trip import Day, Trip, TripItem, TripStatus
from src.domain.exceptions import TripNotFoundError
from src.domain.value_objects.date_range import DateRange
from src.domain.value_objects.destination import Destination
from src.domain.value_objects.preferences import TravelPreferences
from src.domain.value_objects.time_slot import TimeSlot
from src.infrastructure.persistence.models import UserModel
from src.infrastructure.persistence.trip_repository import SQLModelTripRepository


async def _make_user(session: AsyncSession) -> UUID:
    user_id = uuid4()
    user = UserModel(id=user_id, email=f"{user_id.hex[:8]}@test.com", hashed_password="hashed")
    session.add(user)
    await session.commit()
    return user_id


def make_trip(user_id: UUID | None = None) -> Trip:
    return Trip(
        user_id=user_id or uuid4(),
        destination=Destination("东京", "日本"),
        date_range=DateRange(date(2026, 9, 1), date(2026, 9, 3)),
        preferences=TravelPreferences(interests=["美食"], budget_level="high"),
        status=TripStatus.GENERATED,
        days=[
            Day(
                day_number=1,
                date=date(2026, 9, 1),
                items=[
                    TripItem(
                        type="attraction",
                        name="浅草寺",
                        description="东京最古老的寺庙",
                        time_slot=TimeSlot(time(9, 0), time(11, 0)),
                        order=1,
                    )
                ],
            )
        ],
    )


async def test_save_and_get_roundtrip(db_engine):
    async with async_sessionmaker(db_engine, class_=AsyncSession)() as session:
        repo = SQLModelTripRepository(session)
        user_id = await _make_user(session)
        trip = make_trip(user_id)
        await repo.save(trip)

        got = await repo.get_by_id(trip.id, trip.user_id)
        assert got is not None
        assert got.destination.city == "东京"
        assert got.date_range.num_days == 3
        assert got.preferences.interests == ["美食"]
        assert got.status == TripStatus.GENERATED
        assert len(got.days) == 1
        assert got.days[0].items[0].name == "浅草寺"
        time_slot = got.days[0].items[0].time_slot
        assert time_slot is not None
        assert time_slot.start == time(9, 0)


async def test_save_and_get_roundtrip_preserves_cover_image(db_engine):
    """trip-cover-image：days.cover_image 写入与读回都要透传（含 null 分支）。"""
    async with async_sessionmaker(db_engine, class_=AsyncSession)() as session:
        repo = SQLModelTripRepository(session)
        user_id = await _make_user(session)

        with_image = make_trip(user_id)
        with_image.days[0].cover_image = "https://store.is.autonavi.com/showpic/abc"
        await repo.save(with_image)

        without_image = make_trip(user_id)
        await repo.save(without_image)

        got = await repo.get_by_id(with_image.id, with_image.user_id)
        assert got is not None
        assert got.days[0].cover_image == "https://store.is.autonavi.com/showpic/abc"

        got_none = await repo.get_by_id(without_image.id, without_image.user_id)
        assert got_none is not None
        assert got_none.days[0].cover_image is None


async def test_get_returns_none_for_other_users_trip(db_engine):
    async with async_sessionmaker(db_engine, class_=AsyncSession)() as session:
        repo = SQLModelTripRepository(session)
        user_id = await _make_user(session)
        trip = make_trip(user_id)
        await repo.save(trip)

        got = await repo.get_by_id(trip.id, uuid4())
        assert got is None


async def test_list_by_user(db_engine):
    async with async_sessionmaker(db_engine, class_=AsyncSession)() as session:
        repo = SQLModelTripRepository(session)
        user_id = await _make_user(session)
        other_user_id = await _make_user(session)
        await repo.save(make_trip(other_user_id))
        await repo.save(Trip(user_id=user_id, destination=Destination("大阪", "日本"), date_range=DateRange(date(2026, 10, 1), date(2026, 10, 2))))
        await repo.save(Trip(user_id=user_id, destination=Destination("京都", "日本"), date_range=DateRange(date(2026, 11, 1), date(2026, 11, 2))))

        trips = await repo.list_by_user(user_id)
        assert len(trips) == 2


async def test_update_replaces_days(db_engine):
    async with async_sessionmaker(db_engine, class_=AsyncSession)() as session:
        repo = SQLModelTripRepository(session)
        user_id = await _make_user(session)
        trip = make_trip(user_id)
        await repo.save(trip)

        trip.days = [
            Day(day_number=1, date=date(2026, 9, 1), items=[TripItem(type="restaurant", name="筑地寿司", order=1)])
        ]
        trip.status = TripStatus.GENERATED
        updated = await repo.update(trip)

        assert updated.status == TripStatus.GENERATED
        assert len(updated.days) == 1
        assert updated.days[0].items[0].name == "筑地寿司"
        assert updated.days[0].items[0].type == "restaurant"


async def test_update_raises_when_not_found(db_engine):
    async with async_sessionmaker(db_engine, class_=AsyncSession)() as session:
        repo = SQLModelTripRepository(session)
        trip = make_trip()
        try:
            await repo.update(trip)
        except TripNotFoundError:
            pass
        else:
            raise AssertionError("expected TripNotFoundError")


async def test_delete_soft_deletes_trip_hides_from_get(db_engine):
    async with async_sessionmaker(db_engine, class_=AsyncSession)() as session:
        repo = SQLModelTripRepository(session)
        user_id = await _make_user(session)
        trip = make_trip(user_id)
        await repo.save(trip)

        await repo.delete(trip.id, trip.user_id)
        # 软删后 get 返 None（被 deleted_at IS NULL 过滤）。
        assert await repo.get_by_id(trip.id, trip.user_id) is None


async def test_list_by_user_excludes_soft_deleted(db_engine):
    async with async_sessionmaker(db_engine, class_=AsyncSession)() as session:
        repo = SQLModelTripRepository(session)
        user_id = await _make_user(session)
        live = make_trip(user_id)
        gone = make_trip(user_id)
        await repo.save(live)
        await repo.save(gone)
        await repo.delete(gone.id, gone.user_id)

        listed = await repo.list_by_user(user_id)
        ids = [t.id for t in listed]
        assert live.id in ids
        assert gone.id not in ids