from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

from src.domain.entities.user import User
from src.domain.interfaces.user_repository import UserRepository
from src.infrastructure.persistence.models import UserModel


def _to_model(user: User) -> UserModel:
    return UserModel(
        id=user.id,
        email=user.email,
        hashed_password=user.hashed_password,
        display_name=user.display_name,
        created_at=user.created_at,
        token_version=user.token_version,
    )


def _to_domain(model: UserModel) -> User:
    return User(
        id=model.id,
        email=model.email,
        hashed_password=model.hashed_password,
        display_name=model.display_name,
        created_at=model.created_at,
        token_version=model.token_version,
    )


class SQLModelUserRepository(UserRepository):
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def save(self, user: User) -> User:
        # merge 兼容新增与更新：reset_password 经 get_by_id 取回既有用户后改密，
        # 同一 id 走 UPDATE 而非重复 INSERT（避免主键冲突）。
        await self.session.merge(_to_model(user))
        await self.session.commit()
        return user

    async def get_by_id(self, user_id: UUID) -> User | None:
        result = await self.session.execute(
            select(UserModel).where(UserModel.id == user_id)
        )
        model = result.scalar_one_or_none()
        return _to_domain(model) if model else None

    async def get_by_email(self, email: str) -> User | None:
        result = await self.session.execute(
            select(UserModel).where(UserModel.email == email)
        )
        model = result.scalar_one_or_none()
        return _to_domain(model) if model else None
