"""Monitoring scheduler status and controlled execution endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Query
from sqlalchemy import func, select

from app.api.deps import CurrentUser, DbSession
from app.core.config import settings
from app.core.constants import MonitoringState
from app.core.errors import AppError
from app.models import Journey
from app.services.monitoring_scheduler import get_scheduler_diagnostics, run_locked_monitoring_cycle
from app.services.train_data.railradar import RailRadarProvider
from app.services.train_data.service import TrainDataService

router = APIRouter(prefix="/monitoring", tags=["monitoring"])


@router.get("/status")
def monitoring_status(db: DbSession, user: CurrentUser) -> dict:
    """Return monitoring state counts for the current user and safe provider quota."""
    rows = db.execute(
        select(Journey.monitoring_state, func.count(Journey.id))
        .where(Journey.user_id == user.id)
        .group_by(Journey.monitoring_state)
    ).all()
    counts = {state.value: 0 for state in MonitoringState}
    for state_name, count in rows:
        counts[str(state_name)] = int(count)
    data_service = TrainDataService(db)
    provider = data_service.provider_health()
    quota_mgr = (
        data_service.provider.quota
        if isinstance(data_service.provider, RailRadarProvider)
        else None
    )
    return {
        "counts": counts,
        "scheduler": get_scheduler_diagnostics(db, quota_manager=quota_mgr),
        "provider": {
            "name": provider.name,
            "status": provider.status,
            "data_source": provider.data_source,
            "is_live": provider.is_live,
            "checked_at": provider.checked_at,
            "last_data_at": provider.last_data_at,
            "latency_ms": provider.latency_ms,
            "notes": provider.notes,
            "details": provider.details,
        },
    }


@router.post("/run")
def run_monitoring(
    db: DbSession,
    user: CurrentUser,
    force: bool = Query(default=False),
) -> dict:
    """Run one quota-aware monitoring cycle for the user's monitored journeys."""
    if force and not settings.is_development:
        raise AppError(
            "Forced monitoring cycles are disabled in production.",
            status_code=403,
            code="force_monitoring_disabled",
        )
    summary = run_locked_monitoring_cycle(user_id=user.id, force=force)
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
        "refreshed_journey_ids": summary.refreshed_journey_ids,
        "quota": summary.quota,
    }
