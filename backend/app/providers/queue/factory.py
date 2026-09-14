"""Queue factory - selects the implementation from QUEUE_PROVIDER (Phase 12).

Application code (API routes, worker) calls ``get_queue_service()`` and uses the
:class:`QueueService`; it never knows which provider is behind it. The factory
mirrors the Phase 6 storage factory so provider swaps are configuration-only.
"""

from __future__ import annotations

from app.core.config import settings
from app.services.queue import QueueService


def get_queue_service() -> QueueService:
    """Build the queue implementation configured by ``QUEUE_PROVIDER``."""
    provider = settings.queue_provider.strip().lower()
    if provider == "redis":
        return QueueService(
            redis_url=settings.redis_url,
            default_max_attempts=settings.worker_max_attempts,
        )
    raise ValueError(
        f"Unknown QUEUE_PROVIDER {settings.queue_provider!r} "
        "(expected 'redis')."
    )


__all__ = ["QueueService", "get_queue_service"]
