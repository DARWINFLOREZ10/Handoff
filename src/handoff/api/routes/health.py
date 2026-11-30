from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from redis.asyncio import Redis
from sqlalchemy import text

from handoff.core.config import get_settings
from handoff.db.session import engine

router = APIRouter(prefix="/health", tags=["health"])
logger = logging.getLogger(__name__)

# Render and Docker both call these endpoints on a short interval; a hung dependency must
# fail the probe quickly rather than stall it.
CHECK_TIMEOUT_SECONDS = 2.0


async def check_database() -> None:
    async with engine.connect() as connection:
        await connection.execute(text("SELECT 1"))


async def check_redis() -> None:
    client = Redis.from_url(get_settings().redis_url, socket_connect_timeout=CHECK_TIMEOUT_SECONDS)
    try:
        await client.ping()
    finally:
        await client.aclose()


async def _run(name: str, check: Callable[[], Awaitable[None]]) -> bool:
    try:
        async with asyncio.timeout(CHECK_TIMEOUT_SECONDS):
            await check()
    except Exception as exc:
        logger.warning("readiness_check_failed", extra={"check": name, "error": repr(exc)})
        return False
    return True


@router.get("/live")
async def live() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/ready", responses={503: {"description": "A dependency is unavailable."}})
async def ready() -> JSONResponse:
    database, redis = await asyncio.gather(
        _run("database", check_database), _run("redis", check_redis)
    )
    checks = {"database": "ok" if database else "error", "redis": "ok" if redis else "error"}
    healthy = database and redis
    return JSONResponse(
        {"status": "ok" if healthy else "unavailable", "checks": checks},
        status_code=200 if healthy else 503,
    )
