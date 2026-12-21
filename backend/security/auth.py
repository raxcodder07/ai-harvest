"""Password hashing (argon2id) and JWT session token helpers."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError

from backend.config import Settings

_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    """Hash a plaintext password using argon2id."""
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    """Verify a plaintext password against a stored argon2id hash."""
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, InvalidHashError, ValueError):
        return False


def create_access_token(
    *,
    user_id: str,
    email: str,
    settings: Settings,
    expire_minutes: int | None = None,
) -> tuple[str, str, datetime]:
    """Issue a signed JWT with unique `jti` for revocation support."""
    now = datetime.now(UTC)
    ttl = expire_minutes if expire_minutes is not None else settings.ai_harvest_jwt_expire_minutes
    expires_at = now + timedelta(minutes=ttl)
    jti = str(uuid.uuid4())
    payload: dict[str, Any] = {
        "sub": user_id,
        "email": email,
        "jti": jti,
        "iat": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
        "iss": "ai-harvest",
    }
    token = jwt.encode(
        payload,
        settings.ai_harvest_jwt_secret,
        algorithm=settings.ai_harvest_jwt_algorithm,
    )
    return token, jti, expires_at


def decode_access_token(token: str, settings: Settings) -> dict[str, Any]:
    """Decode and validate a JWT access token; raises jwt.PyJWTError on failure."""
    return jwt.decode(
        token,
        settings.ai_harvest_jwt_secret,
        algorithms=[settings.ai_harvest_jwt_algorithm],
        issuer="ai-harvest",
    )
