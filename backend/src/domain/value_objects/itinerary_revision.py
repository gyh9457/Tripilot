"""Frozen server-resolved boundaries for a restricted itinerary replacement."""

from dataclasses import dataclass
from datetime import date as date_type
from uuid import UUID


@dataclass(frozen=True)
class RevisionScope:
    day_id: UUID
    day_number: int
    date: date_type
    period: str
    target_item_ids: tuple[UUID, ...]
    protected_item_ids: tuple[UUID, ...]
    protected_day_ids: tuple[UUID, ...]
    instruction: str
    indoor_required: bool = False
    hotel_replacement: bool = False
    deletion_requested: bool = False
    excluded_item_names: tuple[str, ...] = ()
    excluded_poi_ids: tuple[str, ...] = ()

    @property
    def hotel_only(self) -> bool:
        return self.hotel_replacement

    def to_dict(self) -> dict:
        return {
            "day_id": str(self.day_id),
            "day_number": self.day_number,
            "date": self.date.isoformat(),
            "period": self.period,
            "target_item_ids": [str(i) for i in self.target_item_ids],
            "protected_item_ids": [str(i) for i in self.protected_item_ids],
            "protected_day_ids": [str(i) for i in self.protected_day_ids],
            "instruction": self.instruction,
            "indoor_required": self.indoor_required,
            "hotel_replacement": self.hotel_replacement,
            "deletion_requested": self.deletion_requested,
            "excluded_item_names": list(self.excluded_item_names),
            "excluded_poi_ids": list(self.excluded_poi_ids),
        }

    @classmethod
    def from_dict(cls, data: dict) -> RevisionScope:
        allowed = set(cls.__dataclass_fields__)
        if not isinstance(data, dict) or set(data) - allowed:
            raise ValueError("Unknown revision scope fields")
        if data.get("period") not in {"day", "morning", "afternoon", "evening"}:
            raise ValueError("Invalid revision period")
        if type(data.get("day_number")) is not int or data["day_number"] < 1:
            raise ValueError("Invalid revision day")
        for flag in ("indoor_required", "hotel_replacement", "deletion_requested"):
            if flag in data and type(data[flag]) is not bool:
                raise ValueError("Invalid revision flag")
        for key in ("excluded_item_names", "excluded_poi_ids"):
            values = data.get(key, [])
            if (
                not isinstance(values, list)
                or len(values) > 50
                or any(
                    not isinstance(value, str) or not value.strip() or len(value) > 4000
                    for value in values
                )
            ):
                raise ValueError("Invalid excluded place constraint")
        return cls(
            day_id=UUID(data["day_id"]),
            day_number=data["day_number"],
            date=date_type.fromisoformat(data["date"]),
            period=data["period"],
            target_item_ids=tuple(UUID(i) for i in data["target_item_ids"]),
            protected_item_ids=tuple(UUID(i) for i in data["protected_item_ids"]),
            protected_day_ids=tuple(UUID(i) for i in data["protected_day_ids"]),
            instruction=data["instruction"],
            indoor_required=data.get("indoor_required", False),
            hotel_replacement=data.get("hotel_replacement", False),
            deletion_requested=data.get("deletion_requested", False),
            excluded_item_names=tuple(data.get("excluded_item_names", [])),
            excluded_poi_ids=tuple(data.get("excluded_poi_ids", [])),
        )
