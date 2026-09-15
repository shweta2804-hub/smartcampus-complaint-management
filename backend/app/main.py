"""FastAPI application factory for the SmartCampus backend.

Phase 1 skeleton: health/liveness endpoint only. The router tree grows phase by
phase (auth, complaints, smart engine, analytics, ...) behind the same /api/v1
prefix — see ARCHITECTURE.md section 5.
"""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.health import health_live, router as health_router
from app.api.v1.router import api_router
from app.core.config import settings


def create_app() -> FastAPI:
    application = FastAPI(
        title=settings.app_name,
        description="Cloud-based intelligent college complaint & issue management system.",
        version=settings.version,
        docs_url="/docs",
        openapi_url="/openapi.json",
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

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