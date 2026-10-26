from __future__ import annotations

import datetime
from datetime import date, time
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from src.domain.entities.trip import Trip, TripStatus
from src.domain.value_objects.date_range import DateRange
from src.domain.value_objects.destination import Destination
from src.domain.value_objects.preferences import TravelPreferences
from src.domain.value_objects.requirement import ParsedRequirement

Description = Annotated[str, Field(max_length=2000)]
BoundedList = Annotated[list[Description], Field(max_length=50)]


class DestinationOut(BaseModel):
    city: str
    country: str
    region: str | None = None


class DestinationIn(DestinationOut):
    city: str = Field(max_length=4000)
    country: str = Field(max_length=4000)
    region: str | None = Field(default=None, max_length=4000)


class DateRangeOut(BaseModel):
    start_date: date
    end_date: date


class DateRangeIn(DateRangeOut):
    @model_validator(mode="after")
    def bounded_dates(self):
        if not 1 <= (self.end_date - self.start_date).days + 1 <= 30:
            raise ValueError("date range must contain 1 to 30 days")
        return self


class PreferencesOut(BaseModel):
    interests: list[str] = Field(default_factory=list)
    budget_level: str = "medium"
    pace: str = "moderate"
    accommodation_type: str | None = None


class PreferencesIn(PreferencesOut):
    interests: BoundedList = Field(default_factory=list)
    budget_level: str = Field(default="medium", max_length=4000)
    pace: str = Field(default="moderate", max_length=4000)
    accommodation_type: str | None = Field(default=None, max_length=4000)


class CreateTripRequest(BaseModel):
    destination: DestinationIn
    date_range: DateRangeIn
    preferences: PreferencesIn = Field(default_factory=PreferencesIn)
    # 行程不能脱离会话独立存在（trip-generation spec）。
    # 必填：缺失时由 Pydantic 422 拦截；不可被客户端绕过。
    conversation_id: UUID


class ParsedRequirementOut(BaseModel):
    destination: DestinationOut | None = None
    date_range: DateRangeOut | None = None
    preferences: PreferencesOut = Field(default_factory=PreferencesOut)
    travelers: list[str] = Field(default_factory=list)
    constraints: list[str] = Field(default_factory=list)
    must_visit: list[str] = Field(default_factory=list)
    missing_required: list[str] = Field(default_factory=list)
    intent: str = "planning"
    action: str = "supplement"

    @classmethod
    def from_domain(cls, parsed: ParsedRequirement) -> "ParsedRequirementOut":
        return cls(
            destination=(
                DestinationOut(
                    city=parsed.destination.city,
                    country=parsed.destination.country,
                    region=parsed.destination.region,
                )
                if parsed.destination
                else None
            ),
            date_range=(
                DateRangeOut(
                    start_date=parsed.date_range.start_date,
                    end_date=parsed.date_range.end_date,
                )
                if parsed.date_range
                else None
            ),
            preferences=PreferencesOut(
                interests=parsed.preferences.interests,
                budget_level=parsed.preferences.budget_level,
                pace=parsed.preferences.pace,
                accommodation_type=parsed.preferences.accommodation_type,
            ),
            travelers=parsed.travelers,
            constraints=parsed.constraints,
            must_visit=parsed.must_visit,
            missing_required=parsed.missing_required,
            intent=parsed.intent,
            action=parsed.action,
        )

    def to_domain(self) -> ParsedRequirement:
        return ParsedRequirement(
            destination=(
                Destination(
                    city=self.destination.city,
                    country=self.destination.country,
                    region=self.destination.region,
                )
                if self.destination
                else None
            ),
            date_range=(
                DateRange(
                    start_date=self.date_range.start_date,
                    end_date=self.date_range.end_date,
                )
                if self.date_range
                else None
            ),
            preferences=TravelPreferences(
                interests=self.preferences.interests,
                budget_level=self.preferences.budget_level,
                pace=self.preferences.pace,
                accommodation_type=self.preferences.accommodation_type,
            ),
            travelers=self.travelers,
            constraints=self.constraints,
            must_visit=self.must_visit,
            missing_required=self.missing_required,
            intent=self.intent,
            action=self.action,
        )


class ParseRequirementRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=4000)

    @field_validator("text")
    @classmethod
    def nonblank(cls, value):
        if not value.strip():
            raise ValueError("text must not be blank")
        return value


class TripItemOut(BaseModel):
    id: str
    type: str
    name: str
    description: str = ""
    knowledge_evidence: list[dict] = Field(default_factory=list)
    knowledge_unknowns: list[str] = Field(default_factory=list)
    location: dict | None = None
    start_time: time | None = None
    end_time: time | None = None
    order: int = 0


class DayOut(BaseModel):
    id: str
    day_number: int
    date: datetime.date | None = None
    items: list[TripItemOut] = Field(default_factory=list)
    # 日级封面图（trip-cover-image）：地图服务 POI 图片地址，无图为 null。
    cover_image: str | None = None


class TripOut(BaseModel):
    id: str
    operation_id: UUID | None = None
    run_id: UUID | None = None
    current_version_id: UUID | None = None
    published_run_id: UUID | None = None
    revision: dict | None = None
    destination: DestinationOut
    date_range: DateRangeOut
    preferences: PreferencesOut = Field(default_factory=PreferencesOut)
    status: str
    days: list[DayOut] = Field(default_factory=list)
    conversation_id: UUID | None = None
    # 软删时间戳（trip-generation spec）。非空表示已被软删，
    # 但因仓储已加 deleted_at IS NULL 过滤，正常列表/详情不应见此字段为非空。
    deleted_at: datetime.datetime | None = None
    # generation-hardening D4：行程创建时间，前端据此算「已等待 Xs」，
    # 供断线重连首屏直接计算，刷新后时间一致。
    created_at: datetime.datetime | None = None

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
                        knowledge_evidence=it.knowledge_evidence,
                        knowledge_unknowns=it.knowledge_unknowns,
                        start_time=it.time_slot.start if it.time_slot else None,
                        end_time=it.time_slot.end if it.time_slot else None,
                        order=it.order,
                    )
                )
            days.append(
                DayOut(
                    id=str(d.id),
                    day_number=d.day_number,
                    date=d.date,
                    items=items,
                    cover_image=d.cover_image,
                )
            )
        return cls(
            id=str(trip.id),
            operation_id=trip.operation_id,
            run_id=trip.run_id,
            current_version_id=trip.current_version_id,
            published_run_id=trip.published_run_id,
            revision=trip.revision,
            destination=DestinationOut(
                city=trip.destination.city,
                country=trip.destination.country,
                region=trip.destination.region,
            ),
            date_range=DateRangeOut(
                start_date=trip.date_range.start_date,
                end_date=trip.date_range.end_date,
            ),
            preferences=PreferencesOut(
                interests=trip.preferences.interests,
                budget_level=trip.preferences.budget_level,
                pace=trip.preferences.pace,
                accommodation_type=trip.preferences.accommodation_type,
            ),
            status=trip.status.value,
            days=days,
            conversation_id=trip.conversation_id,
            deleted_at=trip.deleted_at,
            created_at=trip.created_at,
        )


class TripItemIn(TripItemOut):
    id: str = Field(max_length=4000)
    type: str = Field(max_length=4000)
    name: str = Field(max_length=4000)
    description: str = Field(default="", max_length=2000)

    @field_validator("location")
    @classmethod
    def bounded_location(cls, value: dict | None) -> dict | None:
        pending: list[object] = [value]
        while pending:
            item = pending.pop()
            if isinstance(item, str) and len(item) > 4000:
                raise ValueError("location strings must contain at most 4000 characters")
            if isinstance(item, list):
                if len(item) > 50:
                    raise ValueError("location lists must contain at most 50 items")
                pending.extend(item)
            elif isinstance(item, dict):
                pending.extend(item.keys())
                pending.extend(item.values())
        return value


class DayIn(BaseModel):
    id: str = Field(max_length=4000)
    day_number: int
    date: datetime.date | None = None
    items: list[TripItemIn] = Field(min_length=1, max_length=50)
    cover_image: str | None = Field(default=None, max_length=4000)


class UpdateTripRequest(BaseModel):
    baseline_version_id: UUID
    status: str | None = None
    days: list[DayIn] | None = Field(default=None, min_length=1, max_length=50)

    @field_validator("status")
    @classmethod
    def validate_status(cls, v: str | None) -> str | None:
        if v is not None and v not in TripStatus._value2member_map_:
            raise ValueError(
                f"Invalid status: {v}. Must be one of: {list(TripStatus._value2member_map_.keys())}"
            )
        return v
