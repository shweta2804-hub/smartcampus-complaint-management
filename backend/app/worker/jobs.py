"""Worker job handlers (Phase 12).

Each handler is a plain function (payload, db) that performs one job.
The SLA escalation sweep reuses run_escalation_pass from Phase 11.
"""

from __future__ import annotations

import logging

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


def health_ping(payload: dict, db: Session) -> None:
    """No-op handler used by tests and liveness probes."""
    logger.info("worker health ping OK")


JOB_HANDLERS: dict = {
    "sla_escalation_sweep": sla_escalation_sweep,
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
