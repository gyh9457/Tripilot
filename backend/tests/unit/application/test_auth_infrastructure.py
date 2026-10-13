import pytest
from jose import ExpiredSignatureError, jwt as jose_jwt
from uuid import uuid4

from src.domain.exceptions import InvalidTokenError
from src.infrastructure.config import settings
from src.infrastructure.auth.jwt import ALGORITHM, JWTTokenService
from src.infrastructure.auth.password import BcryptPasswordHasher


def test_token_service_requires_configured_secret(monkeypatch):
    monkeypatch.setattr(settings, "jwt_secret", "")
    with pytest.raises(ValueError, match="JWT_SECRET"):
        JWTTokenService()


@pytest.mark.parametrize("secret", ["", "   ", "dev-secret-change-me", "change-me-in-prod"])
def test_token_service_rejects_invalid_environment_secret(monkeypatch, secret):
    monkeypatch.setattr(settings, "jwt_secret", secret)
    with pytest.raises(ValueError, match="JWT_SECRET"):
        JWTTokenService()


@pytest.mark.parametrize("secret", ["", "   ", "dev-secret-change-me", "change-me-in-prod"])
def test_explicit_invalid_secret_does_not_fall_back_to_environment(monkeypatch, secret):
    monkeypatch.setattr(settings, "jwt_secret", "test-environment-secret")
    with pytest.raises(ValueError, match="JWT_SECRET"):
        JWTTokenService(secret=secret)


def test_token_service_uses_environment_secret(monkeypatch):
    monkeypatch.setattr(settings, "jwt_secret", "test-environment-secret")
    svc = JWTTokenService()
    user_id = uuid4()
    token = svc.create_access_token(user_id, token_version=2)
    assert svc.decode_access_token(token) == (user_id, 2)


def test_explicit_secret_takes_precedence_over_environment(monkeypatch):
    monkeypatch.setattr(settings, "jwt_secret", "test-environment-secret")
    svc = JWTTokenService(secret="test-explicit-secret")
    user_id = uuid4()
    token = svc.create_access_token(user_id, token_version=2)
    assert JWTTokenService(secret="test-explicit-secret").decode_access_token(token) == (user_id, 2)
    with pytest.raises(InvalidTokenError):
        JWTTokenService().decode_access_token(token)


def test_hash_and_verify_password():
    hasher = BcryptPasswordHasher()
    hashed = hasher.hash("s3cret-pass")
    assert hashed != "s3cret-pass"
    assert hasher.verify("s3cret-pass", hashed)
    assert not hasher.verify("wrong-pass", hashed)


def test_access_token_roundtrip_includes_version():
    svc = JWTTokenService(secret="test-secret")
    user_id = uuid4()
    token = svc.create_access_token(user_id, token_version=3)
    assert svc.decode_access_token(token) == (user_id, 3)


def test_refresh_token_roundtrip_includes_version():
    svc = JWTTokenService(secret="test-secret")
    user_id = uuid4()
    token = svc.create_refresh_token(user_id, token_version=1)
    assert svc.decode_refresh_token(token) == (user_id, 1)


def test_decode_invalid_token_raises():
    svc = JWTTokenService(secret="test-secret")
    with pytest.raises(InvalidTokenError):
        svc.decode_access_token("not-a-valid-token")


def test_decode_missing_token_version_raises():
    # 旧格式令牌（无 token_version 声明）须转成 InvalidTokenError 而非漏出 KeyError(500)。
    svc = JWTTokenService(secret="test-secret")
    legacy = jose_jwt.encode(
        {"sub": str(uuid4()), "type": "refresh"}, svc.secret, algorithm=ALGORITHM
    )
    with pytest.raises(InvalidTokenError):
        svc.decode_refresh_token(legacy)
    legacy_access = jose_jwt.encode(
        {"sub": str(uuid4()), "type": "access"}, svc.secret, algorithm=ALGORITHM
    )
    with pytest.raises(InvalidTokenError):
        svc.decode_access_token(legacy_access)


def test_decode_token_with_wrong_secret_raises():
    svc = JWTTokenService(secret="test-secret")
    other = JWTTokenService(secret="other-secret")
    token = other.create_access_token(uuid4(), token_version=0)
    with pytest.raises(InvalidTokenError):
        svc.decode_access_token(token)


def test_reset_token_roundtrip():
    svc = JWTTokenService(secret="test-secret")
    user_id = uuid4()
    token = svc.create_password_reset_token(user_id)
    assert svc.decode_password_reset_token(token) == user_id


def test_reset_token_wrong_type_raises():
    svc = JWTTokenService(secret="test-secret")
    access = svc.create_access_token(uuid4(), token_version=0)
    with pytest.raises(InvalidTokenError):
        svc.decode_password_reset_token(access)


def test_expired_reset_token_raises_expired_signature():
    svc = JWTTokenService(secret="test-secret")
    user_id = uuid4()
    token = svc.create_password_reset_token(user_id, minutes=-1)
    with pytest.raises(ExpiredSignatureError):
        svc.decode_password_reset_token(token)
