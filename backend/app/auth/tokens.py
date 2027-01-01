import hashlib
import secrets
from datetime import timedelta

import jwt

from app.core.config import get_settings
from app.core.db import utcnow

_ALGORITHM = "HS256"
_ACCESS = "access"


def create_access_token(user_id: int) -> tuple[str, int]:
    """Returns a signed access token and its lifetime in seconds."""
    settings = get_settings()
    lifetime = timedelta(minutes=settings.access_token_minutes)
    now = utcnow()
    token = jwt.encode(
        {"sub": str(user_id), "typ": _ACCESS, "iat": now, "exp": now + lifetime},
        settings.secret_key.get_secret_value(),
        algorithm=_ALGORITHM,
    )
    return token, int(lifetime.total_seconds())


def decode_access_token(token: str) -> int | None:
    """Returns the user id, or None if the token is invalid or expired."""
    try:
        claims = jwt.decode(
            token,
            get_settings().secret_key.get_secret_value(),
            algorithms=[_ALGORITHM],
            options={"require": ["sub", "exp", "typ"]},
        )
        if claims["typ"] != _ACCESS:
            return None
        return int(claims["sub"])
    except (jwt.InvalidTokenError, ValueError):
        return None


def new_refresh_token() -> tuple[str, str]:
    """Returns a random refresh token and the hash to store for it."""
    raw = secrets.token_urlsafe(48)
    return raw, hash_refresh_token(raw)


def hash_refresh_token(raw: str) -> str:
    # The token is 48 random bytes, so a plain SHA-256 is enough; no slow hash is needed.
    return hashlib.sha256(raw.encode()).hexdigest()
