from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.domain.entities.user import User
from src.infrastructure.persistence.user_repository import SQLModelUserRepository


async def test_save_and_get_by_email(db_engine):
    async with async_sessionmaker(db_engine, class_=AsyncSession)() as session:
        repo = SQLModelUserRepository(session)
        user = User(email="alice@example.com", hashed_password="hashed", display_name="Alice")
        await repo.save(user)

        got = await repo.get_by_email("alice@example.com")
        assert got is not None
        assert got.display_name == "Alice"
        assert got.id == user.id


async def test_get_by_email_returns_none_when_missing(db_engine):
    async with async_sessionmaker(db_engine, class_=AsyncSession)() as session:
        repo = SQLModelUserRepository(session)
        assert await repo.get_by_email("nobody@example.com") is None


async def test_get_by_id(db_engine):
    async with async_sessionmaker(db_engine, class_=AsyncSession)() as session:
        repo = SQLModelUserRepository(session)
        user = User(email="bob@example.com", hashed_password="hashed")
        await repo.save(user)

        got = await repo.get_by_id(user.id)
        assert got is not None
        assert got.email == "bob@example.com"
