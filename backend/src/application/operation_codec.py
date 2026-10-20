"""Private durable domain snapshots used to replay the original API response."""
from dataclasses import asdict, is_dataclass
from datetime import date, datetime, time
from enum import Enum
from uuid import UUID

from src.domain.entities.conversation import Message, MessageRole, MessageType
from src.domain.entities.trip import Day, Trip, TripItem, TripStatus
from src.domain.value_objects.date_range import DateRange
from src.domain.value_objects.destination import Destination
from src.domain.value_objects.preferences import TravelPreferences
from src.domain.value_objects.requirement import ParsedRequirement
from src.domain.value_objects.time_slot import TimeSlot


def encode(value):
    if is_dataclass(value):
        return encode(asdict(value))
    if isinstance(value, dict):
        return {key: encode(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [encode(item) for item in value]
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, (date, datetime, time)):
        return value.isoformat()
    return value


def _dates(value):
    return DateRange(date.fromisoformat(value["start_date"]), date.fromisoformat(value["end_date"]))


def parsed_from(data):
    data = dict(data)
    data["destination"] = Destination(**data["destination"]) if data["destination"] else None
    data["date_range"] = _dates(data["date_range"]) if data["date_range"] else None
    data["preferences"] = TravelPreferences(**data["preferences"])
    return ParsedRequirement(**data)


def message_from(data):
    data = dict(data)
    data["id"], data["conversation_id"] = UUID(data["id"]), UUID(data["conversation_id"])
    data["role"] = MessageRole(data["role"])
    data["type"] = MessageType(data["type"]) if data["type"] else None
    data["created_at"] = datetime.fromisoformat(data["created_at"])
    return Message(**data)


def trip_from(data):
    if data is None:
        return None
    data = dict(data)
    for field in ("id", "user_id", "conversation_id", "operation_id", "run_id", "current_version_id", "published_run_id"):
        if data.get(field):
            data[field] = UUID(data[field])
    data["destination"], data["date_range"] = Destination(**data["destination"]), _dates(data["date_range"])
    data["preferences"], data["status"] = TravelPreferences(**data["preferences"]), TripStatus(data["status"])
    for field in ("created_at", "updated_at", "deleted_at"):
        data[field] = datetime.fromisoformat(data[field]) if data.get(field) else None
    days = []
    for raw in data["days"]:
        day = dict(raw)
        day["id"] = UUID(day["id"])
        day["date"] = date.fromisoformat(day["date"]) if day["date"] else None
        items = []
        for raw_item in day["items"]:
            item = dict(raw_item)
            item["id"] = UUID(item["id"])
            ts = item["time_slot"]
            item["time_slot"] = TimeSlot(time.fromisoformat(ts["start"]), time.fromisoformat(ts["end"])) if ts else None
            items.append(TripItem(**item))
        day["items"] = items
        days.append(Day(**day))
    data["days"] = days
    return Trip(**data)
