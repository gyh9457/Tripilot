from abc import ABC, abstractmethod
from uuid import UUID

from src.domain.entities.trip import TripStatus


class StatusPublisher(ABC):
    @abstractmethod
    async def publish(
        self, trip_id: UUID, status: TripStatus, failed: bool = False,
        run_id: UUID | None = None, operation_state: str | None = None,
    ) -> None: ...
