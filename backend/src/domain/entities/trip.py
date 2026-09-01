from dataclasses import dataclass, field
from datetime import date as date_type, datetime
from enum import Enum
from uuid import UUID, uuid4

from src.domain.value_objects.date_range import DateRange
from src.domain.value_objects.destination import Destination
from src.domain.value_objects.preferences import TravelPreferences
from src.domain.value_objects.time_slot import TimeSlot


class TripStatus(Enum):
    GENERATING = "generating"
    DRAFT = "draft"
    CONFIRMED = "confirmed"
    ARCHIVED = "archived"
    DELETED = "deleted"
    FAILED = "failed"


@dataclass
class TripItem:
    id: UUID = field(default_factory=uuid4)
    type: str = "activity"
    name: str = ""
    description: str = ""
    location: dict | None = None
    time_slot: TimeSlot | None = None
    order: int = 0


@dataclass
class Day:
    id: UUID = field(default_factory=uuid4)
    day_number: int = 1
    date: date_type | None = None
    items: list[TripItem] = field(default_factory=list)


@dataclass
class Trip:
    user_id: UUID
    destination: Destination
    date_range: DateRange
    preferences: TravelPreferences = field(default_factory=TravelPreferences)
    status: TripStatus = TripStatus.GENERATING
    days: list[Day] = field(default_factory=list)
    id: UUID = field(default_factory=uuid4)
    created_at: datetime = field(default_factory=datetime.utcnow)
    updated_at: datetime = field(default_factory=datetime.utcnow)
