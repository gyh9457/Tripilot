from dataclasses import dataclass
from datetime import date

from src.domain.exceptions import InvalidDateRangeError


@dataclass(frozen=True)
class DateRange:
    start_date: date
    end_date: date

    def __post_init__(self) -> None:
        if self.end_date < self.start_date:
            raise InvalidDateRangeError("end_date must be >= start_date")

    @property
    def num_days(self) -> int:
        return (self.end_date - self.start_date).days + 1
