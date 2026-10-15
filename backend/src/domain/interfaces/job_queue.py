from abc import ABC, abstractmethod
from uuid import UUID

from src.domain.value_objects.planning_context import PlanningContext


class JobQueue(ABC):
    @abstractmethod
    async def enqueue_trip_generation(self, trip_id: UUID, user_id: UUID,
                                      context: PlanningContext | None = None, *, run_id: UUID | None = None) -> None: ...
