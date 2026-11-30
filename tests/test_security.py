from __future__ import annotations

from datetime import timedelta

import pytest

from handoff.core.security import (
    InvalidTokenError,
    create_access_token,
    create_token,
    decode_token,
    hash_password,
    verify_password,
)

SUBJECT = "123e4567-e89b-12d3-a456-426614174000"


def test_password_hash_roundtrip() -> None:
    hashed_password = hash_password("strong-pass-123")

    assert hashed_password.startswith("$argon2")
    assert verify_password("strong-pass-123", hashed_password)
    assert not verify_password("wrong-pass-123", hashed_password)


def test_long_password_is_not_truncated() -> None:
    hashed_password = hash_password("a" * 128)

    assert not verify_password("a" * 127, hashed_password)


def test_access_token_carries_subject_and_type() -> None:
    token = create_access_token(SUBJECT)

    assert decode_token(token, "access") == SUBJECT
    with pytest.raises(InvalidTokenError):
        decode_token(token, "refresh")


def test_expired_and_tampered_tokens_are_rejected() -> None:
    expired = create_token(SUBJECT, "access", timedelta(seconds=-1))
    with pytest.raises(InvalidTokenError):
        decode_token(expired, "access")

    header, payload, signature = create_access_token(SUBJECT).split(".")
    with pytest.raises(InvalidTokenError):
        decode_token(f"{header}.{payload}.{signature[::-1]}", "access")
