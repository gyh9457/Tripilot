from abc import ABC, abstractmethod

from src.domain.entities.trip import Trip
from src.domain.value_objects.planning_context import PlanningContext


class ItineraryPlanner(ABC):
    @abstractmethod
    async def generate(self, trip: Trip, context: PlanningContext | None = None) -> Trip: ...
