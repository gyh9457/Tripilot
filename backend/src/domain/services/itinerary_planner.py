from abc import ABC, abstractmethod

from src.domain.entities.trip import Trip
from src.domain.value_objects.planning_context import PlanningContext
from src.domain.value_objects.generation_progress import ProgressCallback


class ItineraryPlanner(ABC):
    @abstractmethod
    async def generate(
        self, trip: Trip, context: PlanningContext | None = None,
        *, progress: ProgressCallback | None = None,
    ) -> Trip: ...
