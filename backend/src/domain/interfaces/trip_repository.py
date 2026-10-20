from abc import ABC, abstractmethod
from uuid import UUID

from src.domain.entities.trip import Trip


class TripRepository(ABC):
    @abstractmethod
    async def save(self, trip: Trip) -> Trip: ...

    @abstractmethod
    async def get_by_id(self, trip_id: UUID, user_id: UUID) -> Trip | None: ...

    @abstractmethod
    async def get_by_conversation_id(
        self, conversation_id: UUID, user_id: UUID
    ) -> Trip | None:
        """按所属会话查非软删行程；用于创建 upsert（conversation-native-ui D1）。"""

    @abstractmethod
    async def list_by_user(self, user_id: UUID) -> list[Trip]: ...

    @abstractmethod
    async def delete(self, trip_id: UUID, user_id: UUID) -> None: ...

    @abstractmethod
    async def update(self, trip: Trip) -> Trip: ...

    async def publish_manual(self, trip: Trip, baseline_version_id: UUID) -> Trip:
        raise NotImplementedError
