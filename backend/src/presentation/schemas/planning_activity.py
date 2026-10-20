from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.domain.value_objects.planning_activity import CODES

HistoryAvailability = Literal["available", "partial", "legacy"]


class PlanningActivityOut(BaseModel):
    model_config = ConfigDict(extra="forbid")
    conversation_id: UUID
    trip_id: UUID
    operation_id: UUID
    run_id: UUID
    activity_id: UUID
    seq: int = Field(ge=1)
    kind: Literal["phase", "tool", "repair", "fallback"]
    code: str
    state: Literal["running", "succeeded", "failed"]
    occurred_at: datetime
    subject: str | None = Field(default=None, max_length=80)
    summary: str | None = Field(default=None, max_length=160)

    @model_validator(mode="after")
    def matched_code(self):
        if self.code not in CODES[self.kind]:
            raise ValueError("activity code does not match kind")
        return self


class PlanningActivitiesPage(BaseModel):
    items: list[PlanningActivityOut]
    next_seq: int
    has_more: bool
    run_state: str
    history_availability: HistoryAvailability


class PlanningRunOut(BaseModel):
    conversation_id: UUID
    trip_id: UUID
    operation_id: UUID
    run_id: UUID
    trigger_message_id: UUID | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    state: str
    history_availability: HistoryAvailability
    revision: dict | None = None
    result_version_id: UUID | None = None
    no_change: bool = False


class PlanningRunsPage(BaseModel):
    items: list[PlanningRunOut]
    next_cursor: str | None
