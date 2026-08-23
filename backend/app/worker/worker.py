"""Background worker entry point (Phase 1 skeleton).

Runs as an independent process (`python -m app.worker.worker`) using the same
container image as the API. Phases 12+ plug the queue consumer and the SLA
watchdog into this loop; the module boundary stays the same.
"""

import logging
import os
import time

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)

logger = logging.getLogger("smartcampus.worker")


def heartbeat_interval() -> int:
    """Read WORKER_HEARTBEAT_SECONDS (default 10), clamped to >= 1."""
    try:
        return max(1, int(os.getenv("WORKER_HEARTBEAT_SECONDS", "10")))
    except ValueError:
        return 10


def main() -> None:
    service = os.getenv("SERVICE_NAME", "smartcampus-worker")
    interval = heartbeat_interval()
    logger.info("%s started (heartbeat every %ds)", service, interval)
    try:
        while True:
            logger.info(
                "%s heartbeat at %s",
                service,
                time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            )
            time.sleep(interval)
    except KeyboardInterrupt:
        logger.info("%s stopped", service)


if __name__ == "__main__":
    main()