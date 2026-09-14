"""Queue provider package (Phase 12)."""

from app.providers.queue.factory import QueueService, get_queue_service

__all__ = ["QueueService", "get_queue_service"]
