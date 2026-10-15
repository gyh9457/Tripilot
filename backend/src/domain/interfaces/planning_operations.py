"""Persistent planning admission and operation identity contracts."""
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from uuid import UUID

ACTIVE_STATES = ("reserved", "dispatch_pending", "queued", "running", "suspect")
TERMINAL_STATES = ("succeeded", "failed", "timed_out", "interrupted")


@dataclass(frozen=True)
class PlanningOperation:
    operation_id: UUID
    state: str
    trip_id: UUID | None = None
    run_id: UUID | None = None
    response: dict | None = None
    response_status: int | None = None
    error: dict | None = None
    deadline: datetime | None = None


class PlanningOperations(Protocol):
    async def reserve(self, operation_id: UUID, user_id: UUID, kind: str,
                      conversation_id: UUID | None, payload: dict, *, message=None) -> PlanningOperation: ...
    async def get(self, operation_id: UUID, user_id: UUID) -> PlanningOperation: ...
    async def complete_response(self, operation_id: UUID, response: dict, status: int, *, trip=None, assistant=None) -> PlanningOperation: ...
    async def fail(self, operation_id: UUID, error: dict, *, state: str = "failed") -> PlanningOperation: ...
    async def claim_run(self, run_id: UUID) -> str: ...
    async def finish_run(self, run_id: UUID, *, trip=None, error: dict | None = None, state: str = "failed") -> bool: ...
