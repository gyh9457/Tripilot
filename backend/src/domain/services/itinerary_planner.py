from abc import ABC, abstractmethod

from src.domain.entities.trip import Trip


class ItineraryPlanner(ABC):
    @abstractmethod
    async def generate(self, trip: Trip) -> Trip: ...
