from datetime import datetime, timedelta, timezone
from uuid import UUID

from jose import ExpiredSignatureError, JWTError, jwt

from src.domain.exceptions import InvalidTokenError
from src.infrastructure.config import settings

ALGORITHM = "HS256"

_INVALID_TYPE = "unexpected token type"


class JWTTokenService:
    def __init__(self, secret: str | None = None) -> None:
        configured_secret = secret if secret is not None else settings.jwt_secret
        if not configured_secret or not configured_secret.strip() or configured_secret.strip() in {
            "dev-secret-change-me", "change-me-in-prod",
        }:
            raise ValueError("JWT_SECRET must be explicitly configured with a non-placeholder secret")
        self.secret = configured_secret

    def create_access_token(self, user_id: UUID, token_version: int, minutes: int = 15) -> str:
        exp = datetime.now(timezone.utc) + timedelta(minutes=minutes)
        return jwt.encode(
            {"sub": str(user_id), "type": "access", "token_version": token_version, "exp": exp},
            self.secret,
            algorithm=ALGORITHM,
        )

    def create_refresh_token(self, user_id: UUID, token_version: int, days: int = 7) -> str:
        exp = datetime.now(timezone.utc) + timedelta(days=days)
        return jwt.encode(
            {"sub": str(user_id), "type": "refresh", "token_version": token_version, "exp": exp},
            self.secret,
            algorithm=ALGORITHM,
        )

    def create_password_reset_token(self, user_id: UUID, minutes: int = 30) -> str:
        exp = datetime.now(timezone.utc) + timedelta(minutes=minutes)
        return jwt.encode(
            {"sub": str(user_id), "type": "reset", "exp": exp},
            self.secret,
            algorithm=ALGORITHM,
        )

    def decode_password_reset_token(self, token: str) -> UUID:
        # 过期保留 ExpiredSignatureError，便于路由区分「链接已过期」与「链接无效」。
        try:
            payload = jwt.decode(token, self.secret, algorithms=[ALGORITHM])
        except ExpiredSignatureError:
            raise
        except JWTError as exc:
            raise InvalidTokenError("invalid reset token") from exc
        if payload.get("type") != "reset":
            raise InvalidTokenError(_INVALID_TYPE)
        return UUID(payload["sub"])

    def _require_claims(self, payload: dict, expected_type: str) -> tuple[UUID, int]:
        if payload.get("type") != expected_type:
            raise InvalidTokenError(_INVALID_TYPE)
        sub = payload.get("sub")
        version = payload.get("token_version")
        if sub is None or version is None:
            raise InvalidTokenError(_INVALID_TYPE)
        try:
            return UUID(sub), int(version)
        except (ValueError, TypeError) as exc:
            raise InvalidTokenError(_INVALID_TYPE) from exc

    def decode_access_token(self, token: str) -> tuple[UUID, int]:
        try:
            payload = jwt.decode(token, self.secret, algorithms=[ALGORITHM])
        except JWTError as exc:
            raise InvalidTokenError("invalid token") from exc
        return self._require_claims(payload, "access")

    def decode_refresh_token(self, token: str) -> tuple[UUID, int]:
        try:
            payload = jwt.decode(token, self.secret, algorithms=[ALGORITHM])
        except JWTError as exc:
            raise InvalidTokenError("invalid token") from exc
        return self._require_claims(payload, "refresh")
