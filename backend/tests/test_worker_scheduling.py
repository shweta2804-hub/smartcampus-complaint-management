"""Automatic SLA escalation scheduling (Phase 12 worker trigger).

The Phase 11 escalation sweep had no scheduler: ``sla_escalation_sweep`` was
registered in ``app/worker/jobs.py`` but nothing ever enqueued it, so escalation
only happened through the manual ADMIN endpoints. The worker now enqueues one
sweep job per ``SLA_ESCALATION_INTERVAL_SECONDS``.

These tests drive the scheduling decision with an in-memory fake queue, so they
need neither Redis nor PostgreSQL. (They deliberately live outside
``test_queue.py``: that module carries a module-level ``skipif`` on Redis
reachability, which would silently skip them wherever Redis is absent.)
"""

from __future__ import annotations

import pytest

from app.worker.worker import SWEEP_JOB_TYPE, enqueue_sweep_if_due


class FakeQueue:
    """Minimal QueueService stand-in that records enqueue calls."""

    def __init__(self, *, fail: bool = False) -> None:
        self.calls: list[tuple[str, dict]] = []
        self._fail = fail

    def enqueue(self, job_type: str, payload: dict | None = None) -> str:
        if self._fail:
            raise RuntimeError("redis unreachable")
        self.calls.append((job_type, payload or {}))
        return "fake-job-id"


def test_first_call_enqueues_exactly_one_sweep():
    queue = FakeQueue()
    deadline = enqueue_sweep_if_due(queue, now=1000.0, next_sweep_at=1000.0, interval=60)
    assert queue.calls == [(SWEEP_JOB_TYPE, {})]
    assert deadline == 1060.0


def test_no_duplicate_sweeps_within_the_interval():
    """Repeated loop iterations inside one window must not re-enqueue."""
    queue = FakeQueue()
    deadline = enqueue_sweep_if_due(queue, now=1000.0, next_sweep_at=1000.0, interval=60)
    for now in (1000.0, 1001.0, 1030.0, 1059.999):
        deadline = enqueue_sweep_if_due(
            queue, now=now, next_sweep_at=deadline, interval=60
        )
    assert len(queue.calls) == 1
    assert deadline == 1060.0


def test_next_sweep_fires_once_the_interval_elapses():
    queue = FakeQueue()
    deadline = enqueue_sweep_if_due(queue, now=1000.0, next_sweep_at=1000.0, interval=60)
    deadline = enqueue_sweep_if_due(queue, now=1060.0, next_sweep_at=deadline, interval=60)
    assert len(queue.calls) == 2
    assert deadline == 1120.0


@pytest.mark.parametrize("interval", [0, -5])
def test_non_positive_interval_disables_the_automatic_sweep(interval: int):
    queue = FakeQueue()
    deadline = enqueue_sweep_if_due(queue, now=1000.0, next_sweep_at=1000.0, interval=interval)
    assert queue.calls == []
    assert deadline == 1000.0  # deadline untouched


def test_queue_failure_is_swallowed_and_retried_next_interval():
    """A Redis outage must not raise out of the worker loop."""
    queue = FakeQueue(fail=True)
    deadline = enqueue_sweep_if_due(queue, now=1000.0, next_sweep_at=1000.0, interval=60)
    assert queue.calls == []
    assert deadline == 1060.0


def test_sweep_job_type_is_dispatchable_by_the_worker():
    from app.worker.jobs import supported_job_types

    assert SWEEP_JOB_TYPE in supported_job_types()


def test_configured_interval_defaults_to_60_seconds():
    from app.core.config import settings

    assert settings.sla_escalation_interval_seconds == 60
