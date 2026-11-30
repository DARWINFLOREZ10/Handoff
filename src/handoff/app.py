from __future__ import annotations

import logging
import time
from collections.abc import Awaitable, Callable
from uuid import uuid4

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse

from handoff import __version__
from handoff.api.errors import install_error_handlers
from handoff.api.router import api_router
from handoff.api.routes import health
from handoff.core.config import get_settings
from handoff.core.logging import configure_logging, log_context

logger = logging.getLogger("handoff.request")

# Render and Docker probe these every few seconds; at INFO they would bury real traffic.
_PROBE_PATHS = frozenset({"/health/live", "/health/ready"})


async def _log_request(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    request_id = request.headers.get("X-Request-ID") or uuid4().hex
    started = time.perf_counter()
    with log_context(request_id=request_id):
        response = await call_next(request)
        logger.log(
            logging.DEBUG if request.url.path in _PROBE_PATHS else logging.INFO,
            "request_completed",
            extra={
                "method": request.method,
                "path": request.url.path,
                "status": response.status_code,
                "duration_ms": round((time.perf_counter() - started) * 1000, 1),
            },
        )
    response.headers["X-Request-ID"] = request_id
    return response


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_level)

    application = FastAPI(
        title=settings.app_name,
        version=__version__,
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url=f"{settings.api_v1_prefix}/openapi.json",
    )

    origins = [origin.strip() for origin in settings.cors_origins.split(",") if origin.strip()]
    application.add_middleware(
        CORSMiddleware,
        allow_origins=origins or ["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    application.middleware("http")(_log_request)
    install_error_handlers(application)
    application.include_router(health.router)

    @application.get("/", include_in_schema=False)
    async def root() -> RedirectResponse:
        return RedirectResponse("/docs")

    application.include_router(api_router, prefix=settings.api_v1_prefix)
    return application
