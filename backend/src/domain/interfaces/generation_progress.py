from typing import Protocol
from uuid import UUID

from src.domain.value_objects.generation_progress import GenerationStage


class GenerationProgressPublisher(Protocol):
    async def current_run(self, trip_id: UUID) -> UUID | None: ...
    async def publish(self, trip_id: UUID, run_id: UUID,
                      stage: GenerationStage, seq: int) -> bool: ...
