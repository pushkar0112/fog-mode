"""Lease-aware background monitoring worker CLI.

Usage:
    python -m app.workers.monitor --once
    python -m app.workers.monitor --interval 120

The CLI delegates to the same PostgreSQL-lease-locked, quota-aware scheduler
used by the FastAPI background loop. Running it alongside API workers therefore
does not create overlapping cycles or duplicate provider requests.
"""

from __future__ import annotations

import argparse
import logging
import os
import socket
import time

from app.core.config import settings
from app.core.logging import configure_logging
from app.services.monitoring_scheduler import run_locked_monitoring_cycle

logger = logging.getLogger("fogmode.worker")


def run_once(*, cycle_interval_seconds: int | None = None) -> int:
    summary = run_locked_monitoring_cycle(
        worker_id=f"cli-worker:{socket.gethostname()}:{os.getpid()}",
        cycle_interval_seconds=cycle_interval_seconds,
    )
    logger.info(
        "monitor_cycle_complete",
        extra={
            "cycle_id": summary.cycle_id,
            "eligible": summary.eligible,
            "checked": summary.checked,
            "skipped": (
                summary.skipped_interval
                + summary.skipped_completed
                + summary.skipped_inflight
            ),
            "skipped_locked": summary.skipped_locked,
            "errors": summary.errors,
            "stopped_quota": summary.stopped_quota,
            "lease_lost": summary.lease_lost,
        },
    )
    return summary.checked


def main() -> None:
    parser = argparse.ArgumentParser(description="Fog Mode monitoring worker")
    parser.add_argument("--once", action="store_true", help="Run one monitoring cycle")
    parser.add_argument(
        "--interval",
        type=int,
        default=120,
        help="Seconds between cycles (default: 120)",
    )
    args = parser.parse_args()
    configure_logging(settings.log_level)
    logger.info("worker_started", extra={"interval": args.interval})
    if args.once:
        run_once(cycle_interval_seconds=settings.monitoring_cycle_interval_seconds)
        return
    while True:
        try:
            run_once(cycle_interval_seconds=max(10, args.interval))
        except Exception:
            logger.exception("monitor_cycle_failed")
        time.sleep(max(10, args.interval))


if __name__ == "__main__":
    main()
