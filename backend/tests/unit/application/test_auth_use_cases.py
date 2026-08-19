import pytest
from uuid import uuid4

from src.application.use_cases.auth_use_cases import AuthUseCases
from src.domain.entities.user import User
from src.domain.exceptions import (
    EmailAlreadyRegisteredError,
    InvalidCredentialsError,
    InvalidTokenError,
)
from src.domain.interfaces.user_repository import UserRepository


class FakeUserRepository(UserRepository):
    def __init__(self):
        self._users: dict = {}

    async def save(self, user: User) -> User:
        self._users[user.email] = user
        return user

    async def get_by_id(self, user_id) -> User | None:
        return next((u for u in self._users.values() if u.id == user_id), None)

    async def get_by_email(self, email: str) -> User | None:
        return self._users.get(email)


class FakeHasher:
    def hash(self, password: str) -> str:
        return f"hashed:{password}"

    def verify(self, plain: str, hashed: str) -> bool:
        return hashed == f"hashed:{plain}"


class FakeTokenService:
    def __init__(self):
        self._ids: dict[str, str] = {}

    def create_access_token(self, user_id) -> str:
        return f"access:{user_id}"

    def create_refresh_token(self, user_id) -> str:
        return f"refresh:{user_id}"

    def decode(self, token: str):
        if not token.startswith("refresh:"):
            raise InvalidTokenError("invalid token")
        return uuid4()  # not used for resolution here


def make_uc(repo=None, hasher=None, tokens=None) -> AuthUseCases:
    return AuthUseCases(
        users=repo or FakeUserRepository(),
        password_hasher=hasher or FakeHasher(),
        token_service=tokens or FakeTokenService(),
    )


async def test_register_hashes_password():
    uc = make_uc()
    user = await uc.register("a@b.com", "password123", "Alice")
    assert user.email == "a@b.com"
    assert user.hashed_password == "hashed:password123"
    assert user.hashed_password != "password123"


async def test_register_duplicate_email_raises():
    uc = make_uc()
    await uc.register("a@b.com", "password123")
    with pytest.raises(EmailAlreadyRegisteredError):
        await uc.register("a@b.com", "password456")


async def test_login_returns_tokens():
    repo = FakeUserRepository()
    uc = make_uc(repo=repo)
    await uc.register("a@b.com", "password123")
    access, refresh = await uc.login("a@b.com", "password123")
    assert access.startswith("access:")
    assert refresh.startswith("refresh:")


async def test_login_wrong_password_raises():
    repo = FakeUserRepository()
    uc = make_uc(repo=repo)
    await uc.register("a@b.com", "password123")
    with pytest.raises(InvalidCredentialsError):
        await uc.login("a@b.com", "wrong")


async def test_refresh_returns_access_token():
    uc = make_uc()
    access = await uc.refresh("refresh:some-refresh-token")
    assert isinstance(access, str)