"""Model → API response serializers.

Kept in one place so the frontend contract is easy to audit and test.
"""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.core.constants import RISK_SEVERITY, RiskLevel
from app.core.errors import NotFoundError
from app.models import (
    AlternativeRecommendation,
    ConnectionAnalysis,
    Journey,
    JourneyLeg,
    Notification,
    Station,
    Train,
)
from app.services.monitor import latest_analyses
from app.services.train_data.service import LegRuntime, TrainDataService

RISK_LABELS = {
    RiskLevel.SAFE.value: "Safe",
    RiskLevel.CAUTION.value: "Caution",
    RiskLevel.HIGH_RISK.value: "High risk",
    RiskLevel.MISSED.value: "Missed",
    RiskLevel.UNKNOWN.value: "Unverified",
}


def station_brief(station: Station) -> dict:
    return {"code": station.code, "name": station.name, "city": station.city}


def train_summary(train: Train) -> dict:
    return {
        "id": train.id,
        "number": train.number,
        "name": train.name,
        "operator": train.operator,
        "source_station": station_brief(train.source_station),
        "destination_station": station_brief(train.destination_station),
        "runs_on": train.runs_on or [],
        "data_source": train.data_source,
        "is_live": False,
        "is_demo": train.is_demo,
        "created_at": train.created_at,
    }


def leg_out(leg: JourneyLeg, runtime: LegRuntime | None) -> dict:
    return {
        "id": leg.id,
        "sequence": leg.sequence,
        "train": train_summary(leg.train),
        "from_station": station_brief(leg.from_station),
        "to_station": station_brief(leg.to_station),
        "service_date": leg.service_date,
        "scheduled_departure": leg.scheduled_departure,
        "scheduled_arrival": leg.scheduled_arrival,
        "estimated_departure": runtime.estimated_departure if runtime else None,
        "estimated_arrival": runtime.estimated_arrival if runtime else None,
        "delay_minutes": runtime.delay_minutes if runtime else None,
        "status": runtime.status_label if runtime else "unknown",
        "platform_from": runtime.from_platform if runtime else None,
        "platform_to": runtime.to_platform if runtime else None,
        "data_source": runtime.data_source if runtime else "simulated",
        "is_live": runtime.is_live if runtime else False,
        "data_captured_at": runtime.data_captured_at if runtime else None,
        "confidence": runtime.confidence if runtime else None,
        "freshness_seconds": runtime.freshness_seconds if runtime else None,
        "is_stale": runtime.is_stale if runtime else True,
        "note": runtime.note if runtime else None,
    }


def alternative_out(alternative: AlternativeRecommendation) -> dict:
    return {
        "id": alternative.id,
        "train": train_summary(alternative.train),
        "from_station": station_brief(alternative.from_station),
        "to_station": station_brief(alternative.to_station),
        "service_date": alternative.service_date,
        "scheduled_departure": alternative.scheduled_departure,
        "scheduled_arrival": alternative.scheduled_arrival,
        "estimated_departure": alternative.estimated_departure,
        "estimated_arrival": alternative.estimated_arrival,
        "transfer_buffer_minutes": alternative.transfer_buffer_minutes,
        "feasibility": alternative.feasibility,
        "rank": alternative.rank,
        "reason": alternative.reason,
        "data_source": alternative.data_source,
        "is_live": alternative.is_live,
        "data_freshness_seconds": alternative.data_freshness_seconds,
    }


def analysis_out(analysis: ConnectionAnalysis) -> dict:
    thresholds = analysis.breakdown.get("thresholds", {}) if analysis.breakdown else {}
    inputs = analysis.inputs or {}
    return {
        "id": analysis.id,
        "journey_id": analysis.journey_id,
        "from_leg_id": analysis.from_leg_id,
        "to_leg_id": analysis.to_leg_id,
        "from_leg_sequence": analysis.from_leg.sequence,
        "to_leg_sequence": analysis.to_leg.sequence,
        "interchange": station_brief(analysis.from_leg.to_station),
        "risk_level": analysis.risk_level,
        "risk_score": analysis.risk_score,
        "feasibility": analysis.feasibility,
        "confidence": analysis.confidence,
        "connection_buffer_minutes": analysis.connection_buffer_minutes,
        "available_transfer_minutes": analysis.available_transfer_minutes,
        "required_transfer_minutes": analysis.required_transfer_minutes,
        "usable_transfer_minutes": analysis.usable_transfer_minutes,
        "boarding_cutoff_minutes": analysis.boarding_cutoff_minutes,
        "transfer_minutes": analysis.transfer_minutes,
        "safety_buffer_minutes": analysis.safety_buffer_minutes,
        "uncertainty_minutes": analysis.uncertainty_minutes,
        "data_freshness_seconds": analysis.data_freshness_seconds,
        "is_data_stale": analysis.is_data_stale,
        "data_source": inputs.get("data_source", "simulated"),
        "is_live": bool(inputs.get("is_live", False)),
        "reasons": analysis.reasons or [],
        "recommended_action": analysis.recommended_action,
        "breakdown": analysis.breakdown or {},
        "thresholds": thresholds,
        "created_at": analysis.created_at,
        "alternatives": [
            alternative_out(alternative)
            for alternative in sorted(analysis.alternatives, key=lambda item: item.rank)
        ],
    }


def journey_summary(
    db: Session,
    journey: Journey,
    *,
    analyses: list[ConnectionAnalysis] | None = None,
    runtimes: list[LegRuntime] | None = None,
    now: datetime | None = None,
    data_service: TrainDataService | None = None,
) -> dict:
    now = now or datetime.now(UTC)
    legs = sorted(journey.legs, key=lambda leg: leg.sequence)
    if runtimes is None:
        service = data_service or TrainDataService(db)
        runtimes = [service.status_for_leg(leg, now=now) for leg in legs]
    if analyses is None:
        analyses = latest_analyses(db, journey.id)

    worst_risk = RiskLevel.SAFE.value if analyses or len(legs) <= 1 else RiskLevel.UNKNOWN.value
    worst_score = 0
    for analysis in analyses:
        if RISK_SEVERITY.get(analysis.risk_level, 0) > RISK_SEVERITY.get(worst_risk, 0):
            worst_risk = analysis.risk_level
            worst_score = analysis.risk_score

    delays = [runtime.delay_minutes for runtime in runtimes if runtime.delay_minutes is not None]
    departure = legs[0].scheduled_departure if legs else None
    arrival = (
        runtimes[-1].estimated_arrival
        if runtimes and runtimes[-1].estimated_arrival
        else (legs[-1].scheduled_arrival if legs else None)
    )
    route_label = (
        f"{legs[0].from_station.city} → {legs[-1].to_station.city}" if legs else "No route"
    )

    return {
        "id": journey.id,
        "name": journey.name,
        "travel_date": journey.travel_date,
        "status": journey.status,
        "created_at": journey.created_at,
        "updated_at": journey.updated_at,
        "leg_count": len(legs),
        "connection_count": max(0, len(legs) - 1),
        "route_label": route_label,
        "departure_time": departure,
        "arrival_time": arrival,
        "delay_minutes": max(delays) if delays else 0,
        "worst_risk": worst_risk,
        "worst_risk_score": worst_score,
        "worst_risk_label": RISK_LABELS.get(worst_risk, "Unverified"),
        "simulated": True,
        "legs": [
            leg_out(leg, runtimes[index] if index < len(runtimes) else None)
            for index, leg in enumerate(legs)
        ],
    }


def journey_detail(
    db: Session,
    journey: Journey,
    *,
    now: datetime | None = None,
) -> dict:
    now = now or datetime.now(UTC)
    analyses = latest_analyses(db, journey.id)
    data_service = TrainDataService(db)
    legs = sorted(journey.legs, key=lambda leg: leg.sequence)
    runtimes = [data_service.status_for_leg(leg, now=now) for leg in legs]
    summary = journey_summary(db, journey, analyses=analyses, runtimes=runtimes, now=now)
    summary.update(
        {
            "notes": journey.notes,
            "connections": [analysis_out(analysis) for analysis in analyses],
            "provider_note": (
                "All train information is simulated demonstration data, not live railway data."
            ),
            "last_refreshed_at": analyses[0].created_at if analyses else None,
        }
    )
    return summary


def notification_out(notification: Notification) -> dict:
    return {
        "id": notification.id,
        "type": notification.type,
        "severity": notification.severity,
        "title": notification.title,
        "message": notification.message,
        "journey_id": notification.journey_id,
        "analysis_id": notification.analysis_id,
        "payload": notification.payload or {},
        "created_at": notification.created_at,
        "read_at": notification.read_at,
    }


def get_journey_or_404(db: Session, journey_id, user_id=None) -> Journey:
    from sqlalchemy import select

    journey = db.scalar(select(Journey).where(Journey.id == journey_id))
    if journey is None or (user_id is not None and journey.user_id != user_id):
        raise NotFoundError("Journey not found.", code="journey_not_found")
    return journey
