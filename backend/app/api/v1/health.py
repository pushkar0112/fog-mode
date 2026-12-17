from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter
from sqlalchemy import text

from app.api.deps import DbSession
from app.core.config import settings
from app.schemas.health import HealthOut
from app.schemas.train import ProviderHealthOut
from app.services.train_data.service import TrainDataService

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthOut)
def health(db: DbSession) -> dict:
    database_status = "ok"
    try:
        db.execute(text("SELECT 1"))
    except Exception:
        database_status = "unavailable"

    try:
        if database_status != "ok":
            db.rollback()
        provider = TrainDataService(db).provider_health()
    except Exception:
        return {
            "status": "degraded",
            "service": settings.app_name,
            "version": settings.app_version,
            "environment": settings.app_env,
            "database": database_status,
            "timestamp": datetime.now(UTC),
            "train_data_provider": "unavailable",
            "train_data_mode": "unavailable",
            "notice": "Health details are unavailable because a required dependency is down.",
        }
    return {
        "status": "ok" if database_status == "ok" else "degraded",
        "service": settings.app_name,
        "version": settings.app_version,
        "environment": settings.app_env,
        "database": database_status,
        "timestamp": datetime.now(UTC),
        "train_data_provider": provider.name,
        "train_data_mode": "live" if provider.is_live else "simulated",
        "notice": (
            provider.notes
            if provider.is_live and provider.notes
            else "Train information is simulated demonstration data. "
            "No live railway feed is configured."
        ),
    }


@router.get("/health/provider", response_model=ProviderHealthOut)
def provider_health(db: DbSession) -> dict:
    """Return safe provider health, quota accounting, and cache diagnostics (no secrets)."""
    provider = TrainDataService(db).provider_health()
    return {
        "name": provider.name,
        "status": provider.status,
        "data_source": provider.data_source,
        "is_live": provider.is_live,
        "checked_at": provider.checked_at,
        "latency_ms": provider.latency_ms,
        "last_data_at": provider.last_data_at,
        "notes": provider.notes,
        "details": provider.details,
    }
