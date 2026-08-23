"""Health / liveness endpoints (Phase 1 skeleton).

`/health/live` proves the API process is up; a full `/health/ready` probe
(database + Redis + storage reachability) is added in Phase 18.
"""

from fastapi import APIRouter

from app.core.config import settings

router = APIRouter(prefix="/health", tags=["health"])


@router.get("/live")
def health_live() -> dict[str, str]:
    """Liveness probe — intentionally unauthenticated (uptime/load-balancer probes)."""
    return {
        "status": "ok",
        "service": "smartcampus-api",
        "version": settings.version,
        "environment": settings.app_env,
    }