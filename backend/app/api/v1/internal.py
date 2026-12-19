"""Internal HMAC-protected endpoints used by the AWS Lambda monitoring invoker."""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Request
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.api.deps import DbSession
from app.core.config import settings
from app.core.errors import AppError
from app.core.internal_auth import verify_internal_signature
from app.models import AwsMonitoringEvent
from app.services.monitoring_scheduler import run_locked_monitoring_cycle
from app.services.notifications.outbox import (
    acknowledge_delivery_results,
    claim_pending_deliveries,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/internal", tags=["internal"])


def _summary_payload(summary: Any, *, status: str) -> dict[str, Any]:
    return {
        "status": status,
        "duplicate": False,
        "cycle_id": summary.cycle_id,
        "eligible": summary.eligible,
        "checked": summary.checked,
        "skipped_locked": summary.skipped_locked,
        "lease_lost": summary.lease_lost,
        "skipped_interval": summary.skipped_interval,
        "skipped_completed": summary.skipped_completed,
        "skipped_inflight": summary.skipped_inflight,
        "stopped_quota": summary.stopped_quota,
        "errors": summary.errors,
        "refreshed_journey_ids": summary.refreshed_journey_ids,
        "quota": summary.quota,
        "notifications": summary.notifications,
        "delivery_batch": [],
        "sns_outbox_enabled": bool(settings.sns_outbox_enabled),
    }


def _empty_payload(*, status: str) -> dict[str, Any]:
    return {
        "status": status,
        "duplicate": False,
        "cycle_id": "",
        "eligible": 0,
        "checked": 0,
        "skipped_locked": False,
        "lease_lost": False,
        "skipped_interval": 0,
        "skipped_completed": 0,
        "skipped_inflight": 0,
        "stopped_quota": False,
        "errors": 0,
        "refreshed_journey_ids": [],
        "quota": {},
        "notifications": [],
        "delivery_batch": [],
        "sns_outbox_enabled": bool(settings.sns_outbox_enabled),
    }


@router.post("/monitoring/run")
async def internal_run_monitoring(request: Request, db: DbSession) -> dict[str, Any]:
    """Run one monitoring cycle and return a claimable SNS delivery batch."""
    body = await request.body()
    event_id, request_id = verify_internal_signature(request.headers, body)
    now = datetime.now(UTC)

    inserted_event_id = db.scalar(
        pg_insert(AwsMonitoringEvent)
        .values(
            event_id=event_id,
            request_id=request_id,
            event_type="scheduled_monitoring",
            status="processing",
            result={},
            received_at=now,
            updated_at=now,
        )
        .on_conflict_do_nothing(index_elements=["event_id"])
        .returning(AwsMonitoringEvent.event_id)
    )
    db.commit()

    if inserted_event_id is None:
        db.expire_all()
        row = db.get(AwsMonitoringEvent, event_id)
        if row is not None and row.status == "completed":
            payload = dict(row.result or {})
            payload["status"] = "duplicate"
            payload["duplicate"] = True
            payload.pop("delivery_batch", None)
            payload["delivery_batch"] = claim_pending_deliveries(
                db, event_id=event_id, now=now
            )
            return payload
        stale_cutoff = now - timedelta(seconds=max(1, settings.internal_event_stale_seconds))
        if row is not None and row.status == "processing" and row.received_at > stale_cutoff:
            payload = _empty_payload(status="duplicate_in_progress")
            payload["duplicate"] = True
            return payload
        if row is not None:
            row.status = "processing"
            row.request_id = request_id
            row.received_at = now
            row.completed_at = None
            row.result = {}
            row.updated_at = now
            db.commit()

    try:
        summary = run_locked_monitoring_cycle(
            worker_id=f"aws-lambda:{event_id[:40]}",
            force=False,
        )
    except Exception:
        logger.exception(
            "internal_monitoring_cycle_failed",
            extra={"cycle_id": "", "reason": "lambda_invocation_error"},
        )
        db.expire_all()
        row = db.get(AwsMonitoringEvent, event_id)
        if row is not None:
            row.status = "failed"
            row.completed_at = datetime.now(UTC)
            row.result = {"status": "failed"}
            row.updated_at = datetime.now(UTC)
            db.commit()
        raise

    payload = _summary_payload(summary, status="completed")
    db.expire_all()
    row = db.get(AwsMonitoringEvent, event_id)
    if row is not None:
        row.status = "completed"
        row.result = payload
        row.completed_at = datetime.now(UTC)
        row.updated_at = datetime.now(UTC)
        db.commit()
    response = {**payload}
    response["delivery_batch"] = claim_pending_deliveries(db, event_id=event_id, now=now)
    logger.info(
        "internal_monitoring_cycle_completed",
        extra={
            "cycle_id": summary.cycle_id,
            "eligible": summary.eligible,
            "checked": summary.checked,
            "errors": summary.errors,
            "stopped_quota": summary.stopped_quota,
        },
    )
    return response


@router.post("/notifications/delivery")
async def internal_notification_delivery(request: Request, db: DbSession) -> dict[str, Any]:
    """Record delivered/failed SNS attempts for claimed outbox rows."""
    body = await request.body()
    event_id, _request_id = verify_internal_signature(request.headers, body)
    try:
        payload = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise AppError(
            "Invalid internal delivery payload.",
            status_code=422,
            code="validation_error",
        ) from exc
    if not isinstance(payload, dict) or not isinstance(payload.get("results"), list):
        raise AppError(
            "Internal delivery results must be a list.",
            status_code=422,
            code="validation_error",
        )
    results = payload["results"]
    if len(results) > 100:
        raise AppError(
            "Too many internal delivery results.",
            status_code=422,
            code="validation_error",
        )
    counts = acknowledge_delivery_results(db, results)
    logger.info(
        "internal_notification_delivery_acknowledged",
        extra={
            "reason": (
                f"delivered={counts['delivered']},failed={counts['failed']},"
                f"ignored={counts['ignored']}"
            ),
            "eligible": len(results),
        },
    )
    return {"status": "acknowledged", "event_id": event_id, **counts}
