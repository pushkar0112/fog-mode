"""Admin-only RBAC endpoints for system monitoring and user directory."""

from __future__ import annotations

import logging

from fastapi import APIRouter, Query
from sqlalchemy import func, select

from app.api.deps import AdminUser, DbSession
from app.core.config import settings
from app.core.constants import MonitoringState
from app.core.errors import AppError
from app.models import Journey, User
from app.schemas.admin import OutboxRequeueRequest
from app.schemas.auth import AuthUserOut
from app.services.monitoring_scheduler import get_scheduler_diagnostics, run_locked_monitoring_cycle
from app.services.notifications.outbox import list_outbox_rows, requeue_failed_deliveries
from app.services.train_data.railradar import RailRadarProvider
from app.services.train_data.service import TrainDataService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/admin", tags=["admin"])


@router.get("/monitoring")
def admin_monitoring(db: DbSession, _admin: AdminUser) -> dict:
    """System-wide monitoring diagnostics (admin role required)."""
    rows = db.execute(
        select(Journey.monitoring_state, func.count(Journey.id)).group_by(
            Journey.monitoring_state
        )
    ).all()
    counts = {state.value: 0 for state in MonitoringState}
    for state_name, count in rows:
        counts[str(state_name)] = int(count)
    data_service = TrainDataService(db)
    quota_mgr = (
        data_service.provider.quota
        if isinstance(data_service.provider, RailRadarProvider)
        else None
    )
    return {
        "counts": counts,
        "scheduler": get_scheduler_diagnostics(db, quota_manager=quota_mgr),
    }


@router.post("/monitoring/run")
def admin_run_monitoring(
    db: DbSession,
    _admin: AdminUser,
    force: bool = Query(default=False),
) -> dict:
    """Run one quota-aware monitoring cycle across all active journeys (admin only)."""
    summary = run_locked_monitoring_cycle(force=force)
    return {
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
        "quota": summary.quota,
    }


@router.get("/users", response_model=list[AuthUserOut])
def admin_users(db: DbSession, _admin: AdminUser) -> list[AuthUserOut]:
    """List registered users without exposing password hashes or tokens."""
    users = db.scalars(select(User).order_by(User.created_at.desc()).limit(100)).all()
    return [AuthUserOut.model_validate(u) for u in users]


@router.get("/notifications/outbox")
def admin_notification_outbox(
    db: DbSession,
    _admin: AdminUser,
    status: str | None = Query(default=None),
    limit: int = Query(default=25, ge=1, le=100),
) -> dict:
    """Inspect SNS outbox rows, optionally filtered by delivery status."""
    if status is not None and status.strip().lower() not in {
        "pending",
        "processing",
        "delivered",
        "failed",
    }:
        raise AppError(
            "Outbox status must be pending, processing, delivered, or failed.",
            status_code=422,
            code="validation_error",
        )
    items = list_outbox_rows(db, status=status, limit=limit)
    return {
        "items": items,
        "count": len(items),
        "status_filter": status.strip().lower() if status else None,
        "limit": limit,
    }


@router.post("/notifications/outbox/requeue")
def admin_requeue_notification_outbox(
    payload: OutboxRequeueRequest,
    db: DbSession,
    admin: AdminUser,
) -> dict:
    """Requeue explicitly selected failed SNS outbox rows with audit logging."""
    if not settings.sns_outbox_enabled:
        raise AppError(
            "SNS outbox is disabled; set SNS_OUTBOX_ENABLED=true before requeuing.",
            status_code=409,
            code="sns_outbox_disabled",
        )
    result = requeue_failed_deliveries(
        db,
        outbox_ids=payload.outbox_ids,
        actor_user_id=admin.id,
        actor_email=admin.email,
        reason=payload.reason,
    )
    logger.info(
        "admin_outbox_requeue_completed",
        extra={
            "admin_user_id": str(admin.id),
            "requested": len(payload.outbox_ids),
            "requeued": result["requeued_count"],
            "skipped": result["skipped_count"],
        },
    )
    return result
