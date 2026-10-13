from src.domain.entities.user import User
from src.domain.exceptions import (
    EmailAlreadyRegisteredError,
    InvalidCredentialsError,
    InvalidTokenError,
)
from src.domain.interfaces.auth import PasswordHasher, TokenService
from src.domain.interfaces.email import EmailSender
from src.domain.interfaces.user_repository import UserRepository
from src.infrastructure.config import settings


class AuthUseCases:
    def __init__(
        self,
        users: UserRepository,
        password_hasher: PasswordHasher,
        token_service: TokenService,
        email_sender: EmailSender,
    ) -> None:
        self.users = users
        self.password_hasher = password_hasher
        self.token_service = token_service
        self.email_sender = email_sender

    async def register(
        self, email: str, password: str, display_name: str | None = None
    ) -> User:
        if await self.users.get_by_email(email):
            raise EmailAlreadyRegisteredError("email already registered")
        user = User(
            email=email,
            hashed_password=self.password_hasher.hash(password),
            display_name=display_name,
        )
        return await self.users.save(user)

    async def login(self, email: str, password: str) -> tuple[str, str]:
        user = await self.users.get_by_email(email)
        if user is None or not user.is_active or not self.password_hasher.verify(password, user.hashed_password):
            raise InvalidCredentialsError("invalid email or password")
        return (
            self.token_service.create_access_token(user.id, user.token_version),
            self.token_service.create_refresh_token(user.id, user.token_version),
        )

    async def refresh(self, refresh_token: str) -> str:
        user_id, token_version = self.token_service.decode_refresh_token(refresh_token)
        user = await self.users.get_by_id(user_id)
        if user is None or not user.is_active:
            raise InvalidCredentialsError("user no longer exists")
        if user.token_version != token_version:
            raise InvalidCredentialsError("session revoked")
        return self.token_service.create_access_token(user.id, user.token_version)

    async def get_user_from_token(self, token: str) -> User:
        user_id, token_version = self.token_service.decode_access_token(token)
        user = await self.users.get_by_id(user_id)
        if user is None or not user.is_active:
            raise InvalidCredentialsError("user no longer exists")
        if user.token_version != token_version:
            raise InvalidCredentialsError("session revoked")
        return user

    async def logout(self, access_token: str | None, refresh_token: str | None) -> None:
        for token, decode in ((access_token, self.token_service.decode_access_token),
                              (refresh_token, self.token_service.decode_refresh_token)):
            if not token:
                continue
            try:
                user_id, version = decode(token)
            except InvalidTokenError:
                continue
            user = await self.users.get_by_id(user_id)
            if user is not None and user.is_active and user.token_version == version:
                await self.users.revoke_sessions(user.id)
                return

    async def request_password_reset(self, email: str) -> None:
        # 防邮箱枚举：任意邮箱均不报错，仅已注册用户才生成并发送重置链接。
        user = await self.users.get_by_email(email)
        if user is None:
            return
        token = self.token_service.create_password_reset_token(user.id)
        link = f"{settings.frontend_url}/reset-password?token={token}"
        self.email_sender.send_reset_link(user.email, link)

    async def reset_password(self, token: str, new_password: str) -> None:
        user_id = self.token_service.decode_password_reset_token(token)
        user = await self.users.get_by_id(user_id)
        if user is None:
            raise InvalidTokenError("invalid token")
        await self.users.update_password_and_revoke(
            user.id, self.password_hasher.hash(new_password)
        )
