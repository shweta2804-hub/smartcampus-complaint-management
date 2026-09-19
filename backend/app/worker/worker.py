"""Background worker entry point (Phase 12).

Replaces the Phase 1 heartbeat loop with a Redis queue consumer. Each
dequeued job is handled inside its own short-lived PostgreSQL session;
success commits, failure rolls back and the queue service re-enqueues for
retry (up to max_attempts).

The Phase 11 SLA escalation sweep has no scheduler of its own: this process
enqueues one ``sla_escalation_sweep`` job every
``SLA_ESCALATION_INTERVAL_SECONDS`` (default 60, 0 disables), so escalation
happens automatically while the manual/admin endpoints keep working.

Run:  python -m app.worker.worker
"""

from __future__ import annotations

import logging
import os
import signal
import time

from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.session import SessionLocal
from app.providers.queue.factory import get_queue_service
from app.worker.jobs import handle_job

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger("smartcampus.worker")

# Phase 16: SIGTERM/SIGINT flip this flag so `docker stop` finishes the
# in-flight job before exiting instead of killing the worker mid-job.
_running = True


def _request_shutdown(signum: int, _frame: object) -> None:
    global _running
    _running = False
    logger.info("signal %s received — finishing current job, then stopping", signum)


def _run_job(queue, job: dict) -> None:
    """Execute one job inside a fresh DB session, then settle status."""
    job_id = job["id"]
    job_type = job["type"]
    payload = job.get("payload", {})
    logger.info("handling job %s (type=%s, attempt=%s)",
                job_id, job_type, job.get("attempts", 1))
    db: Session = SessionLocal()
    try:
        handle_job(job_type, payload, db)
        db.commit()
        queue.mark_done(job_id)
        logger.info("job %s done", job_id)
    except Exception as exc:
        db.rollback()
        queue.mark_failed(job_id, error=str(exc))
        logger.exception("job %s failed: %s", job_id, exc)
    finally:
        db.close()


# Job type of the Phase 11 escalation sweep (handled by app/worker/jobs.py).
SWEEP_JOB_TYPE = "sla_escalation_sweep"


def enqueue_sweep_if_due(
    queue,
    *,
    now: float,
    next_sweep_at: float,
    interval: int,
) -> float:
    """Enqueue one escalation sweep when ``interval`` seconds have elapsed.

    Returns the next scheduled enqueue time (a monotonic-clock value). The
    caller invokes this on every loop iteration and feeds the returned deadline
    straight back in, so at most **one** sweep is enqueued per interval — the
    worker never queues a duplicate sweep per poll. The job then travels the
    normal queue path (Redis -> dequeue -> ``_run_job`` -> own DB session ->
    retry on failure), reusing the existing infrastructure.

    ``interval <= 0`` disables the automatic sweep. A queue outage never
    raises: the failure is logged and the deadline still advances, so a Redis
    blip cannot crash the worker or spam the log.
    """
    if interval <= 0 or now < next_sweep_at:
        return next_sweep_at
    try:
        queue.enqueue(SWEEP_JOB_TYPE, {})
        logger.info("enqueued automatic SLA escalation sweep")
    except Exception:  # Redis down / misconfigured — retry next interval
        logger.exception("could not enqueue the automatic SLA escalation sweep")
    return now + interval


def main() -> None:
    service = os.getenv("SERVICE_NAME", "smartcampus-worker")
    logger.info("%s starting (queue_provider=%s)", service, settings.queue_provider)
    queue = get_queue_service()
    if not queue.ping():
        logger.error("Redis not reachable at %s — worker exiting", settings.redis_url)
        raise SystemExit(1)
    logger.info("connected to Redis; polling for jobs")
    poll = max(1, settings.worker_poll_interval_seconds)
    sweep_interval = settings.sla_escalation_interval_seconds
    # The first sweep runs as soon as the worker starts (overdue complaints are
    # picked up immediately); afterwards one sweep every `sweep_interval`.
    next_sweep_at = time.monotonic()
    logger.info(
        "automatic SLA escalation sweep: %s",
        f"every {sweep_interval}s" if sweep_interval > 0 else "disabled",
    )
    signal.signal(signal.SIGTERM, _request_shutdown)
    signal.signal(signal.SIGINT, _request_shutdown)
    while _running:
        next_sweep_at = enqueue_sweep_if_due(
            queue,
            now=time.monotonic(),
            next_sweep_at=next_sweep_at,
            interval=sweep_interval,
        )
        try:
            job = queue.dequeue(timeout=poll)
        except Exception:
            # Transient Redis/queue blip: back off and retry instead of
            # crash-looping the container (Phase 16 reliability).
            logger.exception("queue error — retrying in %ss", poll)
            time.sleep(poll)
            continue
        if job is None:
            continue
        _run_job(queue, job)
    logger.info("%s stopped", service)


if __name__ == "__main__":
    main()
