from __future__ import annotations

from datetime import UTC, date, datetime

from fastapi import APIRouter
from sqlalchemy import func, select

from app.api.deps import CurrentUser, DbSession
from app.api.serializers import journey_summary, notification_out
from app.core.constants import RiskLevel
from app.models import Notification
from app.schemas.dashboard import DashboardSummaryOut, RiskCounts
from app.services.journeys import list_journeys
from app.services.monitor import latest_analyses
from app.services.train_data.service import TrainDataService

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("/summary", response_model=DashboardSummaryOut)
def dashboard_summary(db: DbSession, user: CurrentUser) -> dict:
    now = datetime.now(UTC)
    journeys = [
        journey
        for journey in list_journeys(db, user, status="active")
        if journey.travel_date >= date.today()
    ]
    counts = RiskCounts()
    summaries = []
    actions: list[str] = []
    next_departure: dict | None = None
    all_analyses = []

    for journey in journeys:
        analyses = latest_analyses(db, journey.id)
        all_analyses.extend(analyses)
        for analysis in analyses:
            if hasattr(counts, analysis.risk_level):
                setattr(counts, analysis.risk_level, getattr(counts, analysis.risk_level) + 1)
            if analysis.risk_level in {
                RiskLevel.CAUTION.value,
                RiskLevel.HIGH_RISK.value,
                RiskLevel.MISSED.value,
                RiskLevel.UNKNOWN.value,
            }:
                action = f"{journey.name}: {analysis.recommended_action}"
                if action not in actions:
                    actions.append(action)

        summary = journey_summary(db, journey, analyses=analyses, now=now)
        summaries.append(summary)
        legs = sorted(journey.legs, key=lambda leg: leg.sequence)
        for leg in legs:
            if (
                next_departure is not None
                and leg.scheduled_departure >= next_departure["departure"]
            ):
                continue
            if leg.scheduled_departure < now and leg.scheduled_departure.date() != now.date():
                continue
            next_departure = {
                "journey_id": str(journey.id),
                "journey_name": journey.name,
                "train_number": leg.train.number,
                "train_name": leg.train.name,
                "station_code": leg.from_station.code,
                "station_name": leg.from_station.name,
                "departure": leg.scheduled_departure,
            }

    unread = (
        db.scalar(
            select(func.count(Notification.id)).where(
                Notification.user_id == user.id, Notification.read_at.is_(None)
            )
        )
        or 0
    )
    recent = db.scalars(
        select(Notification)
        .where(Notification.user_id == user.id)
        .order_by(Notification.created_at.desc())
        .limit(6)
    ).all()

    provider = TrainDataService(db).provider_health()
    return {
        "user": {
            "id": str(user.id),
            "name": user.full_name,
            "email": user.email,
            "is_demo": user.is_demo,
        },
        "active_journeys": summaries,
        "counts": counts.model_dump(),
        "unread_notifications": unread,
        "recent_notifications": [notification_out(item) for item in recent],
        "provider": {
            "name": provider.name,
            "status": provider.status,
            "data_source": provider.data_source,
            "is_live": provider.is_live,
            "checked_at": provider.checked_at,
            "latency_ms": provider.latency_ms,
            "last_data_at": provider.last_data_at,
            "notes": provider.notes,
            "details": provider.details,
        },
        "generated_at": now,
        "simulated": True,
        "next_departure": next_departure,
        "recommended_actions": actions[:5],
    }
