from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter
from sqlalchemy import text

from app.api.deps import DbSession
from app.core.config import settings
from app.schemas.health import HealthOut
from app.services.train_data.service import TrainDataService

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthOut)
def health(db: DbSession) -> dict:
    database_status = "ok"
    try:
        db.execute(text("SELECT 1"))
    except Exception:
        database_status = "unavailable"

    provider = TrainDataService(db).provider_health()
    return {
        "status": "ok" if database_status == "ok" else "degraded",
        "service": settings.app_name,
        "version": settings.app_version,
        "environment": settings.app_env,
        "database": database_status,
        "timestamp": datetime.now(UTC),
        "train_data_provider": provider.name,
        "train_data_mode": "simulated" if not provider.is_live else "live",
        "notice": (
            "Train information is simulated demonstration data. No live railway feed is configured."
        ),
    }
