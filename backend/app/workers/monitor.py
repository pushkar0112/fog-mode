"""Background monitoring worker (local, no Redis required).

Usage:
    python -m app.workers.monitor --once
    python -m app.workers.monitor --interval 120

The worker refreshes every active journey, writes new analyses, and creates
deduplicated notifications. Run it alongside the API for continuous monitoring.
"""

from __future__ import annotations

import argparse
import logging
import time
from datetime import UTC, datetime

from app.core.config import settings
from app.core.logging import configure_logging
from app.db.session import SessionLocal
from app.services.monitor import refresh_all_active_journeys

logger = logging.getLogger("fogmode.worker")


def run_once() -> int:
    db = SessionLocal()
    try:
        results = refresh_all_active_journeys(db, now=datetime.now(UTC))
        notification_count = sum(len(result.notifications) for result in results)
        logger.info(
            "monitor_cycle_complete",
            extra={"journeys": len(results), "notifications": notification_count},
        )
        return notification_count
    finally:
        db.close()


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
        run_once()
        return
    while True:
        try:
            run_once()
        except Exception:
            logger.exception("monitor_cycle_failed")
        time.sleep(max(10, args.interval))


if __name__ == "__main__":
    main()
