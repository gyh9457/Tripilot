"""Calendar predicates for explicit official rules, never a venue holiday policy."""

from datetime import date, timedelta

from lunar_python import Solar


def is_lunar_new_year_eve(day: date) -> bool | None:
    """Use lunar new year's preceding day, including 29-day final lunar months.

    The application intentionally limits checked Gregorian visits to 1900–2099.
    Outside that range the result is unknown, even if the library can calculate it.
    """
    if not 1900 <= day.year <= 2099:
        return None
    try:
        following = day + timedelta(days=1)
        lunar = Solar.fromYmd(following.year, following.month, following.day).getLunar()
    except (ValueError, OverflowError):
        return None
    return lunar.getMonth() == 1 and lunar.getDay() == 1


def in_month_day_period(day: date, start: str, end: str) -> bool:
    """Inclusive official seasonal range; a start after end wraps January 1."""
    start_key = date.fromisoformat(f'2000-{start}').strftime('%m-%d')
    end_key = date.fromisoformat(f'2000-{end}').strftime('%m-%d')
    key = day.strftime('%m-%d')
    return start_key <= key <= end_key if start_key <= end_key else key >= start_key or key <= end_key
