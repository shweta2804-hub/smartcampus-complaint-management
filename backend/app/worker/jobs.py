"""Worker job handlers (Phase 12; Phase 13 adds notification delivery).

Each handler is a plain function (payload, db) that performs one job.
The SLA escalation sweep reuses run_escalation_pass from Phase 11.
"""

from __future__ import annotations

import logging
import uuid

from sqlalchemy.orm import Session

from app.services.sla_service import run_escalation_pass
from app.models.identity import User

logger = logging.getLogger("smartcampus.worker.jobs")


def sla_escalation_sweep(payload: dict, db: Session) -> None:
    """Run one SLA escalation pass over all open, SLA-stamped complaints."""
    actor_id = payload.get("actor_id")
    actor = db.get(User, actor_id) if actor_id else None
    results = run_escalation_pass(db, actor=actor)
    escalated = sum(1 for r in results if r.escalated)
    logger.info("SLA sweep complete: evaluated=%s escalated=%s", len(results), escalated)


def notification_deliver(payload: dict, db: Session) -> None:
    """Deliver one EMAIL notification through the configured email provider.

    Loads the ``Notification`` row (the system of record) and sends it via
    ``get_email_service()``. Raises on any problem so the Phase 12 queue
    retries up to ``max_attempts``: missing row, non-EMAIL channel misuse,
    unknown provider, or a send failure all retry instead of silently dying.
    """
    from app.models.notification import Notification
    from app.providers.email import get_email_service

    raw_id = payload.get("notification_id")
    if not raw_id:
        raise ValueError("notification_deliver job missing 'notification_id'.")
    try:
        notification_id = uuid.UUID(str(raw_id))
    except ValueError:
        raise ValueError(f"Invalid notification_id {raw_id!r}.")
    notification = db.get(Notification, notification_id)
    if notification is None:
        raise ValueError(f"Notification {notification_id} not found.")
    if notification.channel != "EMAIL":
        raise ValueError(
            f"Notification {notification_id} has channel "
            f"{notification.channel!r}, expected 'EMAIL'."
        )
    recipient = db.get(User, notification.user_id)
    if recipient is None or not recipient.is_active:
        raise ValueError(f"Recipient for notification {notification_id} unavailable.")
    get_email_service().send_email(
        to=recipient.email,
        subject=notification.title,
        body=notification.body,
    )
    logger.info("notification %s delivered to %s", notification_id, recipient.email)


def health_ping(payload: dict, db: Session) -> None:
    """No-op handler used by tests and liveness probes."""
    logger.info("worker health ping OK")


JOB_HANDLERS: dict = {
    "sla_escalation_sweep": sla_escalation_sweep,
    "notification_deliver": notification_deliver,
    "health_ping": health_ping,
}


def handle_job(job_type: str, payload: dict, db: Session) -> None:
    """Dispatch a job to its handler. Raises ValueError for unknown types."""
    handler = JOB_HANDLERS.get(job_type)
    if handler is None:
        raise ValueError(f"Unknown job type: {job_type!r}")
    handler(payload, db)


def supported_job_types() -> list:
    return sorted(JOB_HANDLERS.keys())
