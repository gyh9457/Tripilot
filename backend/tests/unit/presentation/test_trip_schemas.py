"""TripOut 契约测试（trip-cover-image D4.1）：每日封面图须经 API 契约透传。"""

from datetime import date
from uuid import uuid4

from src.domain.entities.trip import Day, Trip, TripStatus
from src.domain.value_objects.date_range import DateRange
from src.domain.value_objects.destination import Destination
from src.presentation.schemas.trips import TripOut


def _trip(cover: str | None) -> Trip:
    return Trip(
        user_id=uuid4(),
        destination=Destination("东京", "日本"),
        date_range=DateRange(date(2026, 9, 1), date(2026, 9, 1)),
        status=TripStatus.GENERATED,
        days=[Day(day_number=1, date=date(2026, 9, 1), items=[], cover_image=cover)],
    )


def test_trip_out_serializes_day_cover_image() -> None:
    out = TripOut.from_domain(_trip("https://store.is.autonavi.com/showpic/abc"))
    assert out.days[0].cover_image == "https://store.is.autonavi.com/showpic/abc"
    assert out.model_dump()["days"][0]["cover_image"] == "https://store.is.autonavi.com/showpic/abc"


def test_trip_out_cover_image_is_null_when_absent() -> None:
    out = TripOut.from_domain(_trip(None))
    assert out.days[0].cover_image is None
    assert out.model_dump()["days"][0]["cover_image"] is None
