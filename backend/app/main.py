"""FastAPI application factory for the SmartCampus backend.

The router tree grows phase by phase (auth, complaints, smart engine, analytics,
...) behind the same /api/v1 prefix — see ARCHITECTURE.md section 5.

Phase 19 hardening: browser security headers on every response
(``core/security_headers.py``), interactive docs/OpenAPI disabled in
production, and a generic 500 handler so no internal detail leaks.
"""

import logging

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.v1.health import health_live, router as health_router
from app.api.v1.router import api_router
from app.core.config import settings
from app.core.security_headers import SecurityHeadersMiddleware

logger = logging.getLogger("smartcampus.api")


def create_app() -> FastAPI:
    docs_enabled = settings.api_docs_enabled
    application = FastAPI(
        title=settings.app_name,
        description="Cloud-based intelligent college complaint & issue management system.",
        version=settings.version,
        # Phase 19: the API surface is published only outside production.
        docs_url="/docs" if docs_enabled else None,
        redoc_url="/redoc" if docs_enabled else None,
        openapi_url="/openapi.json" if docs_enabled else None,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    if settings.security_headers_enabled:
        application.add_middleware(
            SecurityHeadersMiddleware,
            production=settings.app_env == "production",
        )

    @application.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        """Log the failure server-side, return a generic body to the caller."""
        logger.exception("Unhandled error on %s %s", request.method, request.url.path)
        return JSONResponse(status_code=500, content={"detail": "Internal server error."})

    application.include_router(api_router, prefix=settings.api_v1_prefix)
    # Phase 16: root-level health endpoints for container/orchestrator probes.
    # /health is the bare liveness alias probed by docker-compose; /health/live
    # and /health/queue are also exposed at the root. The same router remains
    # available under the /api/v1 prefix via api_router — no path breaks.
    application.include_router(health_router)

    @application.get("/health", include_in_schema=False)
    def health_root() -> dict[str, str]:
        return health_live()

    return application


app = create_app()