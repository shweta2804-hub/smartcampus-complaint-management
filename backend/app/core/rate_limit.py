"""In-process rate limiting for credential endpoints (Phase 19).

A deliberately small sliding-window counter — no Redis, no new dependency, no
background thread. It guards the *credential-guessing* surfaces (login,
register, refresh) against brute-force floods and is keyed on
``(client IP, route path)`` so that one noisy client cannot lock everybody
else out.

Known limitation (documented on purpose): counters live in this process's
memory, so the limit is per API worker. A multi-replica deployment would need
a shared store; the interface below would then be backed by Redis instead.
For the single-container Semester-1 deployment this is sufficient.
"""

from __future__ import annotations

import threading
import time
from collections import deque
from collections.abc import Callable

from fastapi import HTTPException, Request, status

from app.core.config import settings

# How often (in checks) to sweep entries that have aged out of the window, so a
# long-running process does not accumulate one deque per IP seen forever.
_SWEEP_EVERY = 1000
_MAX_TRACKED_KEYS = 10_000


class SlidingWindowRateLimiter:
    """Thread-safe sliding-window counter over arbitrary string keys."""

    def __init__(
        self,
        *,
        window_seconds: float = 60.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._window_seconds = window_seconds
        self._clock = clock
        self._events: dict[str, deque[float]] = {}
        self._lock = threading.Lock()
        self._checks = 0

    def check(self, key: str, *, limit: int) -> tuple[bool, int]:
        """Record one hit for ``key``.

        Returns ``(allowed, retry_after_seconds)``. ``retry_after_seconds`` is 0
        when the hit was allowed and the whole window duration rounded up when
        it was rejected.
        """
        now = self._clock()
        cutoff = now - self._window_seconds
        with self._lock:
            self._checks += 1
            if self._checks % _SWEEP_EVERY == 0 or len(self._events) > _MAX_TRACKED_KEYS:
                self._sweep(cutoff)

            events = self._events.get(key)
            if events is None:
                events = deque()
                self._events[key] = events
            else:
                while events and events[0] <= cutoff:
                    events.popleft()

            if len(events) >= limit:
                # Oldest hit still inside the window decides when to retry.
                retry_after = max(1, int(self._window_seconds - (now - events[0])) + 1)
                return False, retry_after

            events.append(now)
            return True, 0

    def reset(self) -> None:
        """Drop every counter (used by tests to start from a clean state)."""
        with self._lock:
            self._events.clear()
            self._checks = 0

    def _sweep(self, cutoff: float) -> None:
        """Remove keys whose last hit has already left the window (lock held)."""
        for key in [k for k, events in self._events.items() if not events or events[-1] <= cutoff]:
            self._events.pop(key, None)


# One limiter for the whole API process. The *limit* is read from settings on
# every request, so changing AUTH_RATE_LIMIT_PER_MINUTE needs no restart of the
# limiter itself (and tests can tighten it at runtime).
credentials_limiter = SlidingWindowRateLimiter(window_seconds=60.0)


def rate_limit_credentials(request: Request) -> None:
    """FastAPI dependency: throttle credential endpoints per (IP, path).

    Disabled when ``AUTH_RATE_LIMIT_PER_MINUTE`` is 0 (used by the test suite
    so a single fast run cannot trip its own limit); every dedicated rate-limit
    test switches it back on explicitly.
    """
    limit = settings.auth_rate_limit_per_minute
    if limit <= 0:
        return
    client_host = request.client.host if request.client else "unknown"
    allowed, retry_after = credentials_limiter.check(
        f"{client_host}:{request.url.path}", limit=limit
    )
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many requests. Please try again later.",
            headers={"Retry-After": str(retry_after)},
        )


__all__ = ["SlidingWindowRateLimiter", "credentials_limiter", "rate_limit_credentials"]