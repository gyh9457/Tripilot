"""Public, content-free progress protocol for one generation run."""

from dataclasses import dataclass
from enum import StrEnum
from collections.abc import Awaitable, Callable
from uuid import UUID


class GenerationStage(StrEnum):
    QUEUED = "queued"
    STARTED = "started"
    GATHERING_INFORMATION = "gathering_information"
    GENERATING = "generating"
    VALIDATING = "validating"
    ENRICHING = "enriching"
    SAVING = "saving"
    COMPLETED = "completed"
    FAILED = "failed"


ProgressCallback = Callable[[GenerationStage], Awaitable[None]]


@dataclass(frozen=True)
class GenerationProgressEvent:
    trip_id: UUID
    run_id: UUID
    stage: GenerationStage
    seq: int
    occurred_at: str

    def to_dict(self) -> dict[str, str | int]:
        return {
            "trip_id": str(self.trip_id),
            "run_id": str(self.run_id),
            "stage": self.stage.value,
            "seq": self.seq,
            "occurred_at": self.occurred_at,
        }
