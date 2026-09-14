"""Health / liveness endpoints (Phase 1 skeleton, Phase 12 queue probe).

`/health/live` proves the API process is up; `/health/queue` reports Redis
reachability and queue depth for the background worker.
"""

from fastapi import APIRouter

from app.core.config import settings
from app.providers.queue import factory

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


@router.get("/queue")
def health_queue() -> dict:
    """Queue readiness probe — Redis reachability + pending job count."""
    queue = factory.get_queue_service()
    ping = queue.ping()
    status = "ok" if ping else "degraded"
    depth = queue.queue_depth() if ping else None
    return {
        "status": status,
        "queue_provider": settings.queue_provider,
        "redis_reachable": ping,
        "pending_jobs": depth,
    }