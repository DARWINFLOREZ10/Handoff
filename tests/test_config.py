from __future__ import annotations

import pytest
from pydantic import ValidationError

from handoff.core.config import DEVELOPMENT_SECRET, Settings, normalize_database_url


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        ("postgres://u:p@db:5432/handoff", "postgresql+asyncpg://u:p@db:5432/handoff"),
        ("postgresql://u:p@db/handoff", "postgresql+asyncpg://u:p@db/handoff"),
        ("postgresql+asyncpg://u:p@db/handoff", "postgresql+asyncpg://u:p@db/handoff"),
    ],
)
def test_database_url_is_normalized_to_asyncpg(given: str, expected: str) -> None:
    assert normalize_database_url(given) == expected
    assert Settings(database_url=given).database_url == expected


def test_sync_url_uses_psycopg() -> None:
    settings = Settings(database_url="postgresql://u:p@db/handoff")

    assert settings.sync_database_url == "postgresql+psycopg://u:p@db/handoff"


@pytest.mark.parametrize("secret", [DEVELOPMENT_SECRET, "x" * 31])
def test_production_refuses_default_or_short_secret(secret: str) -> None:
    with pytest.raises(ValidationError, match="JWT_SECRET_KEY"):
        Settings(environment="production", jwt_secret_key=secret)


def test_production_accepts_a_long_secret() -> None:
    settings = Settings(environment="production", jwt_secret_key="s" * 32)

    assert settings.environment == "production"


def test_local_tolerates_the_development_secret() -> None:
    assert Settings(environment="local", jwt_secret_key=DEVELOPMENT_SECRET).environment == "local"
