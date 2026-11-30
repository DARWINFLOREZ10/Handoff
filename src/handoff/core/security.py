from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
from pwdlib import PasswordHash
from pwdlib.hashers.argon2 import Argon2Hasher

from handoff.core.config import get_settings

password_hash = PasswordHash((Argon2Hasher(),))


class InvalidTokenError(ValueError):
    pass


def hash_password(password: str) -> str:
    return password_hash.hash(password)


def verify_password(password: str, hashed_password: str) -> bool:
    return password_hash.verify(password, hashed_password)


def create_token(subject: str, token_type: str, expires_delta: timedelta) -> str:
    settings = get_settings()
    now = datetime.now(UTC)
    payload: dict[str, Any] = {
        "sub": subject,
        "type": token_type,
        "iat": now,
        "exp": now + expires_delta,
    }
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


def create_access_token(subject: str) -> str:
    minutes = get_settings().jwt_access_token_expire_minutes
    return create_token(subject, "access", timedelta(minutes=minutes))


def create_refresh_token(subject: str) -> str:
    days = get_settings().jwt_refresh_token_expire_days
    return create_token(subject, "refresh", timedelta(days=days))


def decode_token(token: str, expected_type: str | None = None) -> str:
    """Return the subject of a valid token of the expected type."""

    settings = get_settings()
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret_key,
            algorithms=[settings.jwt_algorithm],
            options={"require": ["sub", "exp", "type"]},
        )
    except jwt.PyJWTError as exc:
        raise InvalidTokenError(str(exc)) from exc
    subject = payload["sub"]
    if not isinstance(subject, str) or not subject:
        raise InvalidTokenError("Unexpected token subject.")
    if expected_type is not None and payload["type"] != expected_type:
        raise InvalidTokenError("Unexpected token type.")
    return subject
