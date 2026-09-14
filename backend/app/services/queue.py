"""Redis-backed job queue (Phase 12).

A small, dependency-free (no Celery/RQ) queue abstraction built on top of the
Redis list (LPUSH/BRPOP) + hash primitives. The worker process
(:mod:`app.worker.worker`) consumes jobs dispatched here.

Jobs are JSON-serialised dicts with a stable shape::

    {
        "id": "<uuid>",
        "type": "<job-type>",
        "payload": { ... },
        "attempts": 0,
        "max_attempts": 3,
    }

Job lifecycle (tracked in a Redis hash per job)::

    pending -> processing -> done
                        -> failed  (attempts < max_attempts -> re-enqueued as pending)

Redis keys::

    smartcampus:queue            - list, the pending-job backlog
    smartcampus:job:<id>         - hash, status/attempts/payload per job
    smartcampus:queue:processing - hash, jobs currently being worked
"""

from __future__ import annotations

import json
import logging
import uuid
from datetime import datetime, timezone
from typing import Any

import redis

logger = logging.getLogger("smartcampus.queue")


STATUS_PENDING = "pending"
STATUS_PROCESSING = "processing"
STATUS_DONE = "done"
STATUS_FAILED = "failed"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class QueueService:
    """Thin Redis wrapper for enqueue / dequeue / status tracking."""

    def __init__(
        self,
        redis_url: str,
        queue_key: str = "smartcampus:queue",
        status_prefix: str = "smartcampus:job",
        default_max_attempts: int = 3,
    ):
        self._client = redis.Redis.from_url(
            redis_url, decode_responses=True
        )
        self._queue_key = queue_key
        self._status_prefix = status_prefix
        self._default_max_attempts = default_max_attempts

    # --- connection health -----------------------------------------------

    def ping(self) -> bool:
        """Return True if Redis is reachable."""
        try:
            return bool(self._client.ping())
        except redis.RedisError:
            return False

    # --- enqueue -----------------------------------------------------------

    def enqueue(
        self,
        job_type: str,
        payload: dict[str, Any] | None = None,
        *,
        max_attempts: int | None = None,
        job_id: str | None = None,
    ) -> str:
        """Create a job, persist its status, push it onto the queue. Returns job id."""
        job_id = job_id or uuid.uuid4().hex
        attempts = (
            self._default_max_attempts
            if max_attempts is None
            else max_attempts
        )
        job = {
            "id": job_id,
            "type": job_type,
            "payload": payload or {},
            "attempts": 0,
            "max_attempts": attempts,
        }
        status_key = self._status_key(job_id)
        self._client.hset(
            status_key,
            mapping={
                "id": job_id,
                "type": job_type,
                "status": STATUS_PENDING,
                "attempts": 0,
                "max_attempts": attempts,
                "payload": json.dumps(payload or {}),
                "error": "",
                "created_at": _now(),
                "updated_at": _now(),
            },
        )
        self._client.rpush(self._queue_key, json.dumps(job))
        logger.info("enqueued job %s (type=%s)", job_id, job_type)
        return job_id

    # --- dequeue -----------------------------------------------------------

    def dequeue(self, timeout: int = 5) -> dict | None:
        """Blocking pop of the next job, or None on timeout."""
        result = self._client.blpop(self._queue_key, timeout=timeout)
        if result is None:
            return None
        _, raw = result
        job = json.loads(raw)
        job["attempts"] = job.get("attempts", 0) + 1
        self._mark_processing(job)
        return job

    # --- status tracking ---------------------------------------------------

    def mark_done(self, job_id: str) -> None:
        self._update(job_id, status=STATUS_DONE, error="")

    def mark_failed(self, job_id: str, error: str) -> None:
        status = self._update(job_id, status=STATUS_FAILED, error=error)
        attempts = int(status.get("attempts", 0))
        max_attempts = int(status.get("max_attempts", self._default_max_attempts))
        if attempts < max_attempts:
            payload_raw = status.get("payload", "{}")
            try:
                payload = json.loads(payload_raw) if payload_raw else {}
            except json.JSONDecodeError:
                payload = {}
            self._requeue(
                job_id=job_id,
                job_type=status.get("type", "unknown"),
                payload=payload,
                attempts=attempts,
                max_attempts=max_attempts,
            )
            logger.warning("job %s failed (attempt %s/%s), re-enqueued: %s",
                           job_id, attempts, max_attempts, error)
        else:
            logger.error("job %s permanently failed after %s attempts: %s",
                         job_id, attempts, error)

    def get_status(self, job_id: str) -> dict | None:
        data = self._client.hgetall(self._status_key(job_id))
        if not data:
            return None
        data["attempts"] = int(data.get("attempts", 0))
        data["max_attempts"] = int(data.get("max_attempts", 0))
        return data

    def queue_depth(self) -> int:
        return int(self._client.llen(self._queue_key) or 0)

    def processing_count(self) -> int:
        return int(self._client.hlen(self._processing_key) or 0)

    # --- maintenance -------------------------------------------------------

    def purge(self) -> None:
        """Delete all queue + status keys. FOR TESTS AND EMERGENCIES ONLY."""
        self._client.delete(self._queue_key)
        self._client.delete(self._processing_key)
        for key in self._client.scan_iter(f"{self._status_prefix}:*"):
            self._client.delete(key)

    # --- internals ---------------------------------------------------------

    @property
    def _processing_key(self) -> str:
        return f"{self._queue_key}:processing"

    def _status_key(self, job_id: str) -> str:
        return f"{self._status_prefix}:{job_id}"

    def _requeue(
        self,
        *,
        job_id: str,
        job_type: str,
        payload: dict,
        attempts: int,
        max_attempts: int,
    ) -> None:
        """Re-enqueue a failed job preserving its attempt count (no reset)."""
        job = {
            "id": job_id,
            "type": job_type,
            "payload": payload,
            "attempts": attempts,
            "max_attempts": max_attempts,
        }
        pipe = self._client.pipeline()
        # Reset status to pending but KEEP the current attempt count.
        pipe.hset(
            self._status_key(job_id),
            mapping={
                "status": STATUS_PENDING,
                "attempts": attempts,
                "error": "",
                "updated_at": _now(),
            },
        )
        pipe.rpush(self._queue_key, json.dumps(job))
        pipe.execute()

    def _mark_processing(self, job: dict) -> None:
        job_id = job["id"]
        pipe = self._client.pipeline()
        pipe.hset(self._status_key(job_id), mapping={
            "status": STATUS_PROCESSING,
            "attempts": job["attempts"],
            "updated_at": _now(),
        })
        pipe.hset(self._processing_key, job_id, _now())
        pipe.execute()

    def _update(self, job_id: str, *, status: str, error: str) -> dict:
        status_key = self._status_key(job_id)
        pipe = self._client.pipeline()
        pipe.hset(status_key, mapping={
            "status": status, "error": error, "updated_at": _now(),
        })
        if status in (STATUS_DONE, STATUS_FAILED):
            pipe.hdel(self._processing_key, job_id)
        pipe.execute()
        return self._client.hgetall(status_key)
