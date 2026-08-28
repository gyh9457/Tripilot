from abc import ABC, abstractmethod
from uuid import UUID


class JobQueue(ABC):
    @abstractmethod
    async def enqueue_trip_generation(self, trip_id: UUID, user_id: UUID) -> None: ...
