from datetime import date

import pytest

from src.infrastructure.llm.travel_calendar import is_lunar_new_year_eve


# HKO official conversion tables: T2026e.txt and T2027e.txt. Both have a
# 29-day final lunar month; eve is the day before lunar month 1/day 1.
@pytest.mark.parametrize(('day', 'expected'), [
    (date(2026, 2, 15), False), (date(2026, 2, 16), True), (date(2026, 2, 17), False),
    (date(2027, 2, 4), False), (date(2027, 2, 5), True), (date(2027, 2, 6), False),
])
def test_new_year_eve_uses_next_lunar_new_year_not_fixed_month_day(day, expected):
    assert is_lunar_new_year_eve(day) is expected


@pytest.mark.parametrize('day', [date(1800, 1, 1), date(2200, 1, 1), date.max])
def test_dates_outside_calendar_library_range_are_unknown(day):
    assert is_lunar_new_year_eve(day) is None
