from __future__ import annotations

from functools import lru_cache
from typing import Literal, Self

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEVELOPMENT_SECRET = "local-development-secret-not-for-production"
MIN_PRODUCTION_SECRET_LENGTH = 32

_ASYNC_SCHEME = "postgresql+asyncpg://"
# Render and Heroku-style providers hand out bare libpq URLs; SQLAlchemy needs the driver named.
_BARE_SCHEMES = ("postgres://", "postgresql://")


def normalize_database_url(url: str) -> str:
    for scheme in _BARE_SCHEMES:
        if url.startswith(scheme):
            return _ASYNC_SCHEME + url.removeprefix(scheme)
    return url


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "Handoff"
    environment: Literal["local", "test", "production"] = "local"
    log_level: str = "INFO"
    api_v1_prefix: str = "/api/v1"

    database_url: str = "postgresql+asyncpg://handoff:handoff@127.0.0.1:5432/handoff"
    redis_url: str = "redis://127.0.0.1:6379/0"

    jwt_secret_key: str = Field(default=DEVELOPMENT_SECRET, repr=False)
    jwt_access_token_expire_minutes: int = 15
    jwt_refresh_token_expire_days: int = 7

    cors_origins: str = "http://localhost:3000"

    @field_validator("database_url")
    @classmethod
    def _use_async_driver(cls, value: str) -> str:
        return normalize_database_url(value)

    @model_validator(mode="after")
    def _refuse_weak_secret_in_production(self) -> Self:
        if self.environment == "production" and (
            self.jwt_secret_key == DEVELOPMENT_SECRET
            or len(self.jwt_secret_key) < MIN_PRODUCTION_SECRET_LENGTH
        ):
            raise ValueError(
                "JWT_SECRET_KEY must be set to a value of at least "
                f"{MIN_PRODUCTION_SECRET_LENGTH} characters in production."
            )
        return self

    @property
    def sync_database_url(self) -> str:
        """The same database through psycopg, for Alembic and other synchronous callers."""

        return self.database_url.replace(_ASYNC_SCHEME, "postgresql+psycopg://", 1)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
