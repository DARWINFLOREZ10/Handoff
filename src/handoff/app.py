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

DOCS_DESCRIPTION = """
Runs one HTTP workflow step off the request path. The run and its job commit together, and a
worker delivers the step with an idempotency key and a three-attempt budget.

**Try it here.** No account is needed beforehand:

1. `POST /api/v1/auth/register` with any email and a password of at least 8 characters.
2. **Authorize**: that email as *username*, the same password. Leave *client_id* and
   *client_secret* empty.
3. `GET /api/v1/organizations` returns the organization created for you. Send its `id` as
   `X-Tenant-ID` on the workflow routes.
4. `POST /api/v1/workflows` with a `target_url` (`https://httpbin.org/post` works), start a run
   with `POST /api/v1/workflows/{workflow_id}/runs`, and read it back with
   `GET /api/v1/workflows/{workflow_id}/runs/{run_id}`.

The instance runs on a free plan and sleeps when idle, so the first request can take a minute.
Source: [github.com/DARWINFLOREZ10/Handoff](https://github.com/DARWINFLOREZ10/Handoff).
"""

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
        description=DOCS_DESCRIPTION,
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
