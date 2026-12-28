
from datetime import datetime, timedelta, timezone
from typing import Any

import jwt

from app.core.config import settings


ALGORITHM = "HS256"


def create_access_token(user_id: int, role: str) -> str:
    """Create a signed JWT access token for an authenticated user."""

    now = datetime.now(timezone.utc)

    expire = now + timedelta(
        minutes=settings.access_token_expire_minutes
    )

    payload = {
        "user_id": user_id,
        "role": role,
        "iat": now,
        "exp": expire,
    }

    token = jwt.encode(
        payload,
        settings.secret_key.get_secret_value(),
        algorithm=ALGORITHM,
    )

    return token


def decode_access_token(token: str) -> dict[str, Any]:
    """Decode and validate a JWT access token."""

    return jwt.decode(
        token,
        settings.secret_key.get_secret_value(),
        algorithms=[ALGORITHM],
    )
