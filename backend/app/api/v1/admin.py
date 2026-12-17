"""Admin-only RBAC endpoints for system monitoring and user directory."""

from __future__ import annotations

from fastapi import APIRouter, Query
from sqlalchemy import func, select

from app.api.deps import AdminUser, DbSession
from app.core.constants import MonitoringState
from app.models import Journey, User
from app.schemas.auth import AuthUserOut
from app.services.monitoring_scheduler import get_scheduler_diagnostics, run_locked_monitoring_cycle
from app.services.train_data.railradar import RailRadarProvider
from app.services.train_data.service import TrainDataService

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
