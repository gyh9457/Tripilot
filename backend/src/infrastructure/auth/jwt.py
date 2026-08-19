import os
from datetime import datetime, timedelta, timezone
from uuid import UUID

from jose import JWTError, jwt

from src.domain.exceptions import InvalidTokenError

ALGORITHM = "HS256"
DEFAULT_SECRET = "dev-secret-change-me"


class JWTTokenService:
    def __init__(self, secret: str | None = None) -> None:
        self.secret = secret or os.getenv("JWT_SECRET", DEFAULT_SECRET)

    def create_access_token(self, user_id: UUID, minutes: int = 15) -> str:
        exp = datetime.now(timezone.utc) + timedelta(minutes=minutes)
        return jwt.encode(
            {"sub": str(user_id), "type": "access", "exp": exp},
            self.secret,
            algorithm=ALGORITHM,
        )

    def create_refresh_token(self, user_id: UUID, days: int = 7) -> str:
        exp = datetime.now(timezone.utc) + timedelta(days=days)
        return jwt.encode(
            {"sub": str(user_id), "type": "refresh", "exp": exp},
            self.secret,
            algorithm=ALGORITHM,
        )

    def decode(self, token: str) -> UUID:
        try:
            payload = jwt.decode(token, self.secret, algorithms=[ALGORITHM])
        except JWTError as exc:
            raise InvalidTokenError("invalid token") from exc
        return UUID(payload["sub"])