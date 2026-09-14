"""Email delivery providers (Phase 13).

``get_email_service()`` selects the implementation from ``EMAIL_PROVIDER``,
mirroring the Phase 6 storage and Phase 12 queue factories:

- ``console`` (default, development): logs the message, sends nothing.
- ``smtp``: reserved for a future SMTP implementation.
- ``http``: reserved for a future HTTP email-API implementation.

Only ``console`` is implemented in Semester 1. The worker calls
``send_email``; unknown providers raise so the queue retries the job.
"""

from __future__ import annotations

import logging

from app.core.config import settings

logger = logging.getLogger("smartcampus.email")


class ConsoleEmailService:
    """Log emails instead of sending them (development default)."""

    def send_email(self, *, to: str, subject: str, body: str) -> None:
        logger.info("EMAIL to=%s subject=%r body=%r", to, subject, body)


def get_email_service():
    """Build the email implementation configured by ``EMAIL_PROVIDER``."""
    provider = settings.email_provider.strip().lower()
    if provider == "console":
        return ConsoleEmailService()
    raise ValueError(
        f"Unknown EMAIL_PROVIDER {settings.email_provider!r} "
        "(expected 'console')."
    )


__all__ = ["ConsoleEmailService", "get_email_service"]
