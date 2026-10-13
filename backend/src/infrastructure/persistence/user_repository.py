from typing import Any
from uuid import UUID

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import col, select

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
        is_active=user.is_active,
    )


def _to_domain(model: UserModel) -> User:
    return User(
        id=model.id,
        email=model.email,
        hashed_password=model.hashed_password,
        display_name=model.display_name,
        created_at=model.created_at,
        token_version=model.token_version,
        is_active=model.is_active,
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
            select(UserModel).where(UserModel.id == user_id).execution_options(populate_existing=True)
        )
        model = result.scalar_one_or_none()
        return _to_domain(model) if model else None

    async def get_by_email(self, email: str) -> User | None:
        result = await self.session.execute(
            select(UserModel).where(UserModel.email == email)
        )
        model = result.scalar_one_or_none()
        return _to_domain(model) if model else None

    async def revoke_sessions(self, user_id: UUID) -> None:
        await self.session.execute(update(UserModel).where(col(UserModel.id) == user_id).values(
            token_version=col(UserModel.token_version) + 1
        ))
        await self.session.commit()

    async def set_active(self, user_id: UUID, is_active: bool) -> User | None:
        values: dict[str, Any] = {"is_active": is_active}
        if not is_active:
            values["token_version"] = col(UserModel.token_version) + 1
        result = await self.session.execute(update(UserModel).where(col(UserModel.id) == user_id)
            .values(**values).returning(UserModel).execution_options(populate_existing=True))
        model = result.scalar_one_or_none()
        user = _to_domain(model) if model else None
        await self.session.commit()
        return user

    async def list_users(self) -> list[User]:
        result = await self.session.execute(select(UserModel).order_by(UserModel.email))
        return [_to_domain(model) for model in result.scalars()]

    async def update_password_and_revoke(self, user_id: UUID, hashed_password: str) -> None:
        await self.session.execute(update(UserModel).where(col(UserModel.id) == user_id).values(
            hashed_password=hashed_password, token_version=col(UserModel.token_version) + 1
        ))
        await self.session.commit()
