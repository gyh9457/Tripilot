"""Validate requirements from HTTP or model extraction before storing a new trip."""

from src.domain.exceptions import InvalidDateRangeError, RequirementLimitError
from src.domain.value_objects.date_range import DateRange
from src.domain.value_objects.destination import Destination
from src.domain.value_objects.preferences import TravelPreferences
from src.domain.value_objects.requirement import ParsedRequirement


def validate_trip_requirements(
    destination: Destination | None,
    date_range: DateRange | None,
    preferences: TravelPreferences,
) -> None:
    if date_range is not None and date_range.num_days > 30:
        raise InvalidDateRangeError("date range must contain at most 30 days")
    strings = [preferences.budget_level, preferences.pace, preferences.accommodation_type]
    if destination is not None:
        strings.extend([destination.city, destination.country, destination.region])
    if any(value is not None and len(value) > 4000 for value in strings):
        raise RequirementLimitError("需求字段过长，请缩短后重试")
    _validate_list(preferences.interests)


def _validate_list(values: list[str]) -> None:
    if len(values) > 50 or any(len(value) > 2000 for value in values):
        raise RequirementLimitError("需求列表过长，请缩短后重试")


def validate_parsed_requirement(parsed: ParsedRequirement) -> None:
    validate_trip_requirements(parsed.destination, parsed.date_range, parsed.preferences)
    for values in [
        parsed.travelers,
        parsed.constraints,
        parsed.must_visit,
        parsed.missing_required,
    ]:
        _validate_list(values)
