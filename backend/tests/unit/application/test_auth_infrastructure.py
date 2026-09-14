import pytest
from jose import ExpiredSignatureError
from uuid import uuid4

from src.domain.exceptions import InvalidTokenError
from src.infrastructure.auth.jwt import JWTTokenService
from src.infrastructure.auth.password import BcryptPasswordHasher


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
