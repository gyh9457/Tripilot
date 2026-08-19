from uuid import UUID

from src.domain.entities.user import User
from src.domain.exceptions import (
    EmailAlreadyRegisteredError,
    InvalidCredentialsError,
    InvalidTokenError,
)
from src.domain.interfaces.auth import PasswordHasher, TokenService
from src.domain.interfaces.user_repository import UserRepository


class AuthUseCases:
    def __init__(
        self,
        users: UserRepository,
        password_hasher: PasswordHasher,
        token_service: TokenService,
    ) -> None:
        self.users = users
        self.password_hasher = password_hasher
        self.token_service = token_service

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
        if user is None or not self.password_hasher.verify(password, user.hashed_password):
            raise InvalidCredentialsError("invalid email or password")
        return (
            self.token_service.create_access_token(user.id),
            self.token_service.create_refresh_token(user.id),
        )

    async def refresh(self, refresh_token: str) -> str:
        user_id = self._decode_uid(refresh_token)
        return self.token_service.create_access_token(user_id)

    async def get_user_from_token(self, token: str) -> User:
        user_id = self._decode_uid(token)
        user = await self.users.get_by_id(user_id)
        if user is None:
            raise InvalidCredentialsError("user no longer exists")
        return user

    def _decode_uid(self, token: str) -> UUID:
        try:
            return self.token_service.decode(token)
        except InvalidTokenError:
            raise
        except Exception as exc:  # pragma: no cover - defensive
            raise InvalidTokenError("invalid token") from exc