
import pytest
import jwt

from app.security.token import (
    create_access_token,
    decode_access_token,
)


def test_create_access_token():
    token = create_access_token(
        user_id=1,
        role="user",
    )

    assert isinstance(token, str)
    assert len(token) > 0


def test_decode_access_token():
    token = create_access_token(
        user_id=1,
        role="user",
    )

    payload = decode_access_token(token)

    assert payload["user_id"] == 1
    assert payload["role"] == "user"
    assert "exp" in payload
    assert "iat" in payload


def test_decode_invalid_access_token():
    with pytest.raises(jwt.InvalidTokenError):
        decode_access_token("invalid.jwt.token")
