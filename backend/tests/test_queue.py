"""Phase 12 tests '''''''''''''''''''''''''' Redis Queue + Worker.

Covers the mandated matrix: queue enqueue/dequeue round-trip, job status lifecycle,
retry-on-failure with max_attempts, unknown-job-type dispatch, worker job handling,
and the health/queue endpoint.

Runs against a real Redis. If Redis is unreachable, the whole suite is skipped
(same pattern as the DB fixtures) so CI stays green without a Redis server.
"""

from __future__ import annotations

import os
import pytest
import redis

from app.core.config import settings
from app.providers.queue.factory import get_queue_service
from app.worker.jobs import handle_job, supported_job_types, sla_escalation_sweep


def _redis_reachable() -> bool:
    try:
        r = redis.Redis.from_url(settings.redis_url, decode_responses=True)
        return bool(r.ping())
    except redis.RedisError:
        return False


pytestmark = pytest.mark.skipif(
    not _redis_reachable(),
    reason=f"Redis not reachable at {settings.redis_url} — queue tests skipped.",
)


@pytest.fixture()
def queue():
    """Fresh, purged QueueService for each test."""
    q = get_queue_service()
    q.purge()
    yield q
    q.purge()


class TestQueueService:
    def test_ping_returns_true_when_reachable(self, queue):
        assert queue.ping() is True

    def test_enqueue_returns_job_id(self, queue):
        job_id = queue.enqueue("health_ping", {"x": 1})
        assert isinstance(job_id, str)
        assert len(job_id) > 0

    def test_enqueue_tracks_status_as_pending(self, queue):
        job_id = queue.enqueue("health_ping")
        status = queue.get_status(job_id)
        assert status is not None
        assert status["status"] == "pending"
        assert status["type"] == "health_ping"
        assert status["attempts"] == 0

    def test_queue_depth_increments(self, queue):
        assert queue.queue_depth() == 0
        queue.enqueue("health_ping")
        queue.enqueue("health_ping")
        assert queue.queue_depth() == 2

    def test_dequeue_round_trip(self, queue):
        queue.enqueue("health_ping", {"key": "value"})
        job = queue.dequeue(timeout=2)
        assert job is not None
        assert job["type"] == "health_ping"
        assert job["payload"] == {"key": "value"}
        assert job["attempts"] == 1

    def test_dequeue_marks_processing(self, queue):
        job_id = queue.enqueue("health_ping")
        queue.dequeue(timeout=2)
        status = queue.get_status(job_id)
        assert status["status"] == "processing"
        assert queue.processing_count() >= 1

    def test_dequeue_empty_returns_none(self, queue):
        assert queue.dequeue(timeout=1) is None

    def test_mark_done_settles_status(self, queue):
        job_id = queue.enqueue("health_ping")
        queue.dequeue(timeout=2)
        queue.mark_done(job_id)
        status = queue.get_status(job_id)
        assert status["status"] == "done"
        assert status["error"] == ""

    def test_get_status_missing_returns_none(self, queue):
        assert queue.get_status("does-not-exist") is None


class TestRetryBehavior:
    def test_mark_failed_re_enqueues_within_max_attempts(self, queue):
        job_id = queue.enqueue("health_ping", max_attempts=3)
        queue.dequeue(timeout=2)
        queue.mark_failed(job_id, error="boom")
        # Re-enqueued as pending for retry
        status = queue.get_status(job_id)
        assert status["status"] == "pending"
        assert status["attempts"] == 1
        assert queue.queue_depth() == 1

    def test_mark_failed_permanent_after_max_attempts(self, queue):
        job_id = queue.enqueue("health_ping", max_attempts=2)
        # Attempt 1
        queue.dequeue(timeout=2)
        queue.mark_failed(job_id, error="boom1")
        # Attempt 2 (final)
        queue.dequeue(timeout=2)
        queue.mark_failed(job_id, error="boom2")
        status = queue.get_status(job_id)
        assert status["status"] == "failed"
        assert "boom2" in status["error"]
        assert queue.queue_depth() == 0


class TestJobHandlers:
    def test_supported_job_types_includes_sla_and_ping(self):
        types = supported_job_types()
        assert "sla_escalation_sweep" in types
        assert "health_ping" in types

    def test_handle_job_unknown_type_raises(self):
        with pytest.raises(ValueError, match="Unknown job type"):
            handle_job("nope", {}, None)

    def test_health_ping_handler_runs(self):
        # No exception; handler is a no-op.
        handle_job("health_ping", {}, None)


class TestHealthQueueEndpoint:
    def test_health_queue_returns_structure(self, client):
        response = client.get("/api/v1/health/queue")
        assert response.status_code == 200
        body = response.json()
        assert "status" in body
        assert "redis_reachable" in body
        assert "queue_provider" in body
        assert "pending_jobs" in body

    def test_health_queue_degraded_when_redis_down(self, client, monkeypatch):
        """When Redis is unreachable the endpoint reports degraded, not 500."""
        import app.providers.queue.factory as factory
        class FakeQueue:
            def ping(self):
                return False
            def queue_depth(self):
                return 0
        monkeypatch.setattr(factory, "get_queue_service", lambda: FakeQueue())
        response = client.get("/api/v1/health/queue")
        assert response.status_code == 200
        assert response.json()["status"] == "degraded"
        assert response.json()["redis_reachable"] is False
