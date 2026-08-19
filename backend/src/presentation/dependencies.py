from collections.abc import AsyncIterator

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from src.application.use_cases.auth_use_cases import AuthUseCases
from src.application.use_cases.trip_use_cases import TripUseCases
from src.domain.entities.user import User
from src.domain.exceptions import InvalidCredentialsError
from src.domain.interfaces.auth import PasswordHasher, TokenService
from src.domain.interfaces.trip_repository import TripRepository
from src.domain.interfaces.user_repository import UserRepository
from src.infrastructure.auth.jwt import JWTTokenService
from src.infrastructure.auth.password import BcryptPasswordHasher
from src.infrastructure.llm.planner import LiteLLMItineraryPlanner
from src.infrastructure.persistence.database import get_session
from src.infrastructure.persistence.trip_repository import SQLModelTripRepository
from src.infrastructure.persistence.user_repository import SQLModelUserRepository

_bearer = HTTPBearer(auto_error=False)


def get_trip_repository(session: AsyncSession = Depends(get_session)) -> TripRepository:
    return SQLModelTripRepository(session)


def get_user_repository(session: AsyncSession = Depends(get_session)) -> UserRepository:
    return SQLModelUserRepository(session)


def get_password_hasher() -> PasswordHasher:
    return BcryptPasswordHasher()


def get_token_service() -> TokenService:
    return JWTTokenService()


def get_auth_use_cases(
    user_repo: UserRepository = Depends(get_user_repository),
    hasher: PasswordHasher = Depends(get_password_hasher),
    tokens: TokenService = Depends(get_token_service),
) -> AuthUseCases:
    return AuthUseCases(users=user_repo, password_hasher=hasher, token_service=tokens)


def get_trip_use_cases(
    trip_repo: TripRepository = Depends(get_trip_repository),
) -> TripUseCases:
    return TripUseCases(trips=trip_repo, planner=LiteLLMItineraryPlanner())


async def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
    auth: AuthUseCases = Depends(get_auth_use_cases),
) -> User:
    if creds is None:
        raise InvalidCredentialsError("missing authorization header")
    return await auth.get_user_from_token(creds.credentials)