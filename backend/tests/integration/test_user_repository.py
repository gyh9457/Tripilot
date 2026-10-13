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


async def test_disable_enable_preserves_revocation(db_engine):
    factory = async_sessionmaker(db_engine, class_=AsyncSession)
    async with factory() as session:
        repo = SQLModelUserRepository(session)
        user = await repo.save(User(email='active@example.com', hashed_password='hashed'))
        persisted = await repo.get_by_id(user.id)
        assert persisted is not None
        assert persisted.is_active
        disabled = await repo.set_active(user.id, False)
        assert disabled is not None
        assert not disabled.is_active
        assert disabled.token_version == 1
        enabled = await repo.set_active(user.id, True)
        assert enabled is not None
        assert enabled.is_active
        assert enabled.token_version == 1
        assert [u.email for u in await repo.list_users()] == [user.email]


async def test_concurrent_revocation_does_not_lose_updates(db_engine):
    import asyncio
    factory = async_sessionmaker(db_engine, class_=AsyncSession)
    async with factory() as session:
        user = await SQLModelUserRepository(session).save(User(email='revoke@example.com', hashed_password='hashed'))
    async def revoke():
        async with factory() as session:
            await SQLModelUserRepository(session).revoke_sessions(user.id)
    await asyncio.gather(*(revoke() for _ in range(10)))
    async with factory() as session:
        updated = await SQLModelUserRepository(session).get_by_id(user.id)
        assert updated is not None
        assert updated.token_version == 10


async def test_concurrent_password_resets_preserve_all_revocations(db_engine):
    import asyncio

    from src.application.use_cases.auth_use_cases import AuthUseCases
    from tests.unit.application.test_auth_use_cases import (
        FakeEmailSender,
        FakeHasher,
        FakeTokenService,
    )
    factory = async_sessionmaker(db_engine, class_=AsyncSession)
    async with factory() as session:
        user = await SQLModelUserRepository(session).save(User(email='reset@example.com', hashed_password='hashed'))
    async def reset():
        async with factory() as session:
            uc = AuthUseCases(SQLModelUserRepository(session), FakeHasher(), FakeTokenService(), FakeEmailSender())
            await uc.reset_password(f'reset:{user.id}', 'new-password')
    await asyncio.gather(*(reset() for _ in range(10)))
    async with factory() as session:
        updated = await SQLModelUserRepository(session).get_by_id(user.id)
        assert updated is not None
        assert updated.token_version == 10
        assert updated.hashed_password == 'hashed:new-password'
