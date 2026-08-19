from __future__ import annotations

import datetime
from datetime import date, time

from pydantic import BaseModel, Field, field_validator

from src.domain.entities.trip import Trip, TripStatus


class DestinationIn(BaseModel):
    city: str
    country: str
    region: str | None = None


class DateRangeIn(BaseModel):
    start_date: date
    end_date: date


class PreferencesIn(BaseModel):
    interests: list[str] = Field(default_factory=list)
    budget_level: str = "medium"
    pace: str = "moderate"
    accommodation_type: str | None = None


class CreateTripRequest(BaseModel):
    destination: DestinationIn
    date_range: DateRangeIn
    preferences: PreferencesIn = Field(default_factory=PreferencesIn)


class TripItemOut(BaseModel):
    id: str
    type: str
    name: str
    description: str = ""
    location: dict | None = None
    start_time: time | None = None
    end_time: time | None = None
    order: int = 0


class DayOut(BaseModel):
    id: str
    day_number: int
    date: datetime.date | None = None
    items: list[TripItemOut] = Field(default_factory=list)


class TripOut(BaseModel):
    id: str
    destination: DestinationIn
    date_range: DateRangeIn
    preferences: PreferencesIn = Field(default_factory=PreferencesIn)
    status: str
    days: list[DayOut] = Field(default_factory=list)

    @classmethod
    def from_domain(cls, trip: Trip) -> "TripOut":
        days = []
        for d in trip.days:
            items = []
            for it in d.items:
                items.append(
                    TripItemOut(
                        id=str(it.id),
                        type=it.type,
                        name=it.name,
                        description=it.description,
                        location=it.location,
                        start_time=it.time_slot.start if it.time_slot else None,
                        end_time=it.time_slot.end if it.time_slot else None,
                        order=it.order,
                    )
                )
            days.append(
                DayOut(id=str(d.id), day_number=d.day_number, date=d.date, items=items)
            )
        return cls(
            id=str(trip.id),
            destination=DestinationIn(
                city=trip.destination.city,
                country=trip.destination.country,
                region=trip.destination.region,
            ),
            date_range=DateRangeIn(
                start_date=trip.date_range.start_date,
                end_date=trip.date_range.end_date,
            ),
            preferences=PreferencesIn(
                interests=trip.preferences.interests,
                budget_level=trip.preferences.budget_level,
                pace=trip.preferences.pace,
                accommodation_type=trip.preferences.accommodation_type,
            ),
            status=trip.status.value,
            days=days,
        )


class UpdateTripRequest(BaseModel):
    status: str | None = None
    days: list[DayOut] | None = None

    @field_validator("status")
    @classmethod
    def validate_status(cls, v: str | None) -> str | None:
        if v is not None and v not in TripStatus._value2member_map_:
            raise ValueError(
                f"Invalid status: {v}. Must be one of: {list(TripStatus._value2member_map_.keys())}"
            )
        return v