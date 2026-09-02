import pytest
from datetime import date, time

from src.domain.exceptions import InvalidDateRangeError
from src.domain.value_objects.date_range import DateRange
from src.domain.value_objects.destination import Destination
from src.domain.value_objects.preferences import TravelPreferences
from src.domain.value_objects.time_slot import TimeSlot


def test_destination_requires_city_and_country():
    d = Destination(city="东京", country="日本")
    assert d.city == "东京"
    assert d.country == "日本"
    assert d.region is None
    assert hash(d) == hash(Destination("东京", "日本"))


def test_destination_is_immutable():
    d = Destination("东京", "日本")
    with pytest.raises(Exception):
        setattr(d, "city", "大阪")


def test_date_range_valid():
    dr = DateRange(date(2026, 9, 1), date(2026, 9, 5))
    assert dr.num_days == 5


def test_date_range_invalid_raises():
    with pytest.raises(InvalidDateRangeError):
        DateRange(date(2026, 9, 5), date(2026, 9, 1))


def test_time_slot_holds_times():
    ts = TimeSlot(time(9, 0), time(11, 0))
    assert ts.start == time(9, 0)
    assert ts.end == time(11, 0)


def test_preferences_defaults():
    p = TravelPreferences()
    assert p.interests == []
    assert p.budget_level == "medium"
    assert p.pace == "moderate"
