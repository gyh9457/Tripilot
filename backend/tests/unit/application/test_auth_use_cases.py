import pytest
from uuid import UUID, uuid4

from src.application.use_cases.auth_use_cases import AuthUseCases
from src.domain.entities.user import User
from src.domain.exceptions import (
    EmailAlreadyRegisteredError,
    InvalidCredentialsError,
    InvalidTokenError,
)
from src.domain.interfaces.email import EmailSender
from src.domain.interfaces.user_repository import UserRepository


class FakeUserRepository(UserRepository):
    def __init__(self):
        self._users: dict = {}

    async def save(self, user: User) -> User:
        self._users[user.email] = user
        return user

    async def get_by_id(self, user_id) -> User | None:
        return next((u for u in self._users.values() if u.id == user_id), None)

    async def update_password_and_revoke(self, user_id, hashed_password):
        user = await self.get_by_id(user_id)
        assert user is not None
        user.hashed_password = hashed_password
        user.token_version += 1

    async def get_by_email(self, email: str) -> User | None:
        return self._users.get(email)


class FakeHasher:
    def hash(self, password: str) -> str:
        return f"hashed:{password}"

    def verify(self, plain: str, hashed: str) -> bool:
        return hashed == f"hashed:{plain}"


class FakeTokenService:
    def create_access_token(self, user_id, token_version, minutes=15) -> str:
        return f"access:{user_id}:{token_version}"

    def create_refresh_token(self, user_id, token_version, days=7) -> str:
        return f"refresh:{user_id}:{token_version}"

    def create_password_reset_token(self, user_id, minutes=30) -> str:
        return f"reset:{user_id}"

    def decode_password_reset_token(self, token: str) -> UUID:
        if not token.startswith("reset:"):
            raise InvalidTokenError("invalid reset token")
        return UUID(token[len("reset:") :])

    def decode_access_token(self, token: str):
        if not token.startswith("access:"):
            raise InvalidTokenError("invalid token")
        uid, tv = token[len("access:") :].split(":")
        return UUID(uid), int(tv)

    def decode_refresh_token(self, token: str):
        if not token.startswith("refresh:"):
            raise InvalidTokenError("invalid token")
        uid, tv = token[len("refresh:") :].split(":")
        return UUID(uid), int(tv)


class FakeEmailSender:
    def __init__(self):
        self.sent: list[tuple[str, str]] = []

    def send_reset_link(self, email: str, link: str) -> None:
        self.sent.append((email, link))


def make_uc(repo=None, hasher=None, tokens=None, email_sender=None) -> AuthUseCases:
    return AuthUseCases(
        users=repo or FakeUserRepository(),
        password_hasher=hasher or FakeHasher(),
        token_service=tokens or FakeTokenService(),
        email_sender=email_sender or FakeEmailSender(),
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
    repo = FakeUserRepository()
    uc = make_uc(repo=repo)
    user = await uc.register("a@b.com", "password123")
    _, refresh = await uc.login("a@b.com", "password123")
    # refresh 须查用户并比对 token_version，版本一致返回新 access。
    access = await uc.refresh(refresh)
    uid, tv = uc.token_service.decode_access_token(access)
    assert uid == user.id
    assert tv == user.token_version


async def test_refresh_rejected_when_token_version_mismatch():
    repo = FakeUserRepository()
    uc = make_uc(repo=repo)
    user = await uc.register("a@b.com", "password123")
    _, refresh = await uc.login("a@b.com", "password123")
    # 直接抬高版本（模拟重置密码吊销），旧 refresh 应被拒。
    user.token_version += 1
    with pytest.raises(InvalidCredentialsError):
        await uc.refresh(refresh)


async def test_request_password_reset_does_not_leak_existence():
    repo = FakeUserRepository()
    email_sender = FakeEmailSender()
    uc = make_uc(repo=repo, email_sender=email_sender)
    await uc.register("a@b.com", "password123")
    # 已注册邮箱：静默成功，且发送了链接。
    await uc.request_password_reset("a@b.com")
    # 未注册邮箱：同样不报错（防枚举），但无链接发出。
    await uc.request_password_reset("nobody@b.com")
    assert len(email_sender.sent) == 1
    assert email_sender.sent[0][0] == "a@b.com"
    assert email_sender.sent[0][1].startswith("https://localhost:3000/reset-password?token=")


async def test_reset_password_updates_hash_and_revokes_sessions():
    repo = FakeUserRepository()
    uc = make_uc(repo=repo)
    user = await uc.register("a@b.com", "password123")
    _, old_refresh = await uc.login("a@b.com", "password123")

    reset_token = uc.token_service.create_password_reset_token(user.id)
    await uc.reset_password(reset_token, "newpassword123")

    # 新密码可登录。
    assert (await uc.login("a@b.com", "newpassword123"))[0]
    # 旧 refresh 因 token_version 自增而失效。
    with pytest.raises(InvalidCredentialsError):
        await uc.refresh(old_refresh)


async def test_reset_password_invalid_token_raises():
    uc = make_uc()
    # 合法格式但用户不存在：decode 成功、查无用户 → 视为无效令牌。
    reset_token = uc.token_service.create_password_reset_token(uuid4())
    with pytest.raises(InvalidTokenError):
        await uc.reset_password(reset_token, "newpassword123")
