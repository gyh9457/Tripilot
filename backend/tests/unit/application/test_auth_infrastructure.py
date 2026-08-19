import pytest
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


def test_token_roundtrip():
    svc = JWTTokenService(secret="test-secret")
    user_id = uuid4()
    access = svc.create_access_token(user_id)
    refresh = svc.create_refresh_token(user_id)
    assert svc.decode(access) == user_id
    assert svc.decode(refresh) == user_id


def test_decode_invalid_token_raises():
    svc = JWTTokenService(secret="test-secret")
    with pytest.raises(InvalidTokenError):
        svc.decode("not-a-valid-token")


def test_decode_token_with_wrong_secret_raises():
    svc = JWTTokenService(secret="test-secret")
    other = JWTTokenService(secret="other-secret")
    token = other.create_access_token(uuid4())
    with pytest.raises(InvalidTokenError):
        svc.decode(token)