from abc import ABC, abstractmethod
from uuid import UUID

from src.domain.entities.user import User


class UserRepository(ABC):
    @abstractmethod
    async def save(self, user: User) -> User: ...

    @abstractmethod
    async def get_by_id(self, user_id: UUID) -> User | None: ...

    @abstractmethod
    async def get_by_email(self, email: str) -> User | None: ...

    async def revoke_sessions(self, user_id: UUID) -> None:
        raise NotImplementedError

    async def set_active(self, user_id: UUID, is_active: bool) -> User | None:
        raise NotImplementedError

    async def list_users(self) -> list[User]:
        raise NotImplementedError

    async def update_password_and_revoke(self, user_id: UUID, hashed_password: str) -> None:
        raise NotImplementedError
