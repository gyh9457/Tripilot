from dataclasses import dataclass, field
from datetime import date as date_type, datetime, timezone
from enum import Enum
from uuid import UUID, uuid4

from src.domain.value_objects.date_range import DateRange
from src.domain.value_objects.destination import Destination
from src.domain.value_objects.preferences import TravelPreferences
from src.domain.value_objects.time_slot import TimeSlot


def _utc_now() -> datetime:
    # datetime.utcnow() 已弃用；保持 naive（与 DB 列一致），仅替换实现
    return datetime.now(timezone.utc).replace(tzinfo=None)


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
    created_at: datetime = field(default_factory=_utc_now)
    updated_at: datetime = field(default_factory=_utc_now)
    conversation_id: UUID | None = None
