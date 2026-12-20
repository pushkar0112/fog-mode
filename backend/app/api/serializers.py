"""Model → API response serializers.

Kept in one place so the frontend contract is easy to audit and test.
"""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.core.constants import RISK_SEVERITY, RiskLevel, TrainStatus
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
from app.services.personalisation import profile_brief, resolve_journey_profile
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
    provider_status = runtime.status if runtime else None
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
        "source_updated_at": (
            provider_status.source_updated_at if provider_status else None
        ),
        "fetched_at": provider_status.fetched_at if provider_status else None,
        "current_station_code": (
            provider_status.current_station_code if provider_status else None
        ),
        "current_station_name": (
            provider_status.current_station_name if provider_status else None
        ),
        "next_station_code": provider_status.next_station_code if provider_status else None,
        "next_station_name": provider_status.next_station_name if provider_status else None,
        "provider_expected_arrival": (
            provider_status.expected_arrival if provider_status else None
        ),
        "provider_actual_arrival": (
            provider_status.actual_arrival if provider_status else None
        ),
        "next_platform": provider_status.platform if provider_status else None,
        "confidence": runtime.confidence if runtime else None,
        "freshness_seconds": runtime.freshness_seconds if runtime else None,
        "is_stale": runtime.is_stale if runtime else True,
        "note": runtime.note if runtime else None,
        "booking_class": leg.booking_class,
        "booking_coach": leg.booking_coach,
        "booking_seat": leg.booking_seat,
        "booking_reference": leg.booking_reference,
        "boarding_confirmed_at": leg.boarding_confirmed_at,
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
        "walking_requirement_minutes": alternative.walking_requirement_minutes,
        "boarding_allowance_minutes": alternative.boarding_allowance_minutes,
        "safety_buffer_minutes": alternative.safety_buffer_minutes,
        "personalised_required_minutes": alternative.personalised_required_minutes,
        "waiting_minutes": alternative.waiting_minutes,
        "additional_transfers": alternative.additional_transfers or 0,
        "data_basis": alternative.data_basis or "timetable_only",
        "booking_verification_required": True,
        "feasibility": alternative.feasibility,
        "rank": alternative.rank,
        "reason": alternative.reason,
        "data_source": alternative.data_source,
        "is_live": alternative.is_live,
        "data_freshness_seconds": alternative.data_freshness_seconds,
    }


def _personalised_fields(analysis: ConnectionAnalysis, thresholds: dict) -> dict:
    breakdown = analysis.breakdown or {}
    calc = breakdown.get("calculation", {}) or {}
    data = breakdown.get("data", {}) or {}
    walking = analysis.transfer_minutes
    boarding = float(analysis.boarding_cutoff_minutes)
    safety = float(analysis.safety_buffer_minutes)
    required = calc.get("personalised_required_minutes")
    if required is None and walking is not None:
        required = round(walking + boarding + safety, 1)
    margin = analysis.connection_buffer_minutes
    blocked = analysis.risk_level in {RiskLevel.MISSED.value, RiskLevel.UNKNOWN.value}
    tolerance = calc.get("additional_delay_tolerance_minutes")
    if tolerance is None:
        tolerance = 0.0 if (blocked or margin is None) else max(0.0, round(margin, 1))
    high_risk = float(thresholds.get("high_risk_buffer_minutes", 5.0))
    before_high_risk = calc.get("delay_tolerance_before_high_risk_minutes")
    if before_high_risk is None:
        before_high_risk = (
            0.0 if (blocked or margin is None) else max(0.0, round(margin - high_risk, 1))
        )
    return {
        "walking_requirement_minutes": walking,
        "boarding_allowance_minutes": boarding,
        "personalised_required_minutes": required,
        "remaining_margin_minutes": margin,
        "additional_delay_tolerance_minutes": tolerance,
        "delay_tolerance_before_high_risk_minutes": before_high_risk,
        "personalisation": breakdown.get("personalisation") or {},
        "data_captured_at": data.get("captured_at"),
    }


def analysis_out(analysis: ConnectionAnalysis) -> dict:
    thresholds = analysis.breakdown.get("thresholds", {}) if analysis.breakdown else {}
    inputs = analysis.inputs or {}
    personalised = _personalised_fields(analysis, thresholds)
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
        **personalised,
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

    if analyses:
        worst_risk = RiskLevel.SAFE.value
        worst_score = 0
        for analysis in analyses:
            if RISK_SEVERITY.get(analysis.risk_level, 0) > RISK_SEVERITY.get(
                worst_risk, 0
            ):
                worst_risk = analysis.risk_level
                worst_score = analysis.risk_score
    else:
        # A single leg has no transfer risk, but it must not be presented as SAFE
        # when its train status is unknown, cancelled, or stale/unavailable.
        single_runtime = runtimes[0] if len(runtimes) == 1 else None
        single_known = bool(
            single_runtime is not None
            and single_runtime.status is not None
            and single_runtime.status.status in {TrainStatus.ON_TIME, TrainStatus.DELAYED}
            and not single_runtime.is_stale
        )
        safe_without_connections = len(legs) <= 1 and single_known
        worst_risk = (
            RiskLevel.SAFE.value if safe_without_connections else RiskLevel.UNKNOWN.value
        )
        worst_score = 0 if safe_without_connections else 50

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
    profile, profile_origin = resolve_journey_profile(
        db, journey, journey.user if journey.user_id else None
    )

    return {
        "id": journey.id,
        "name": journey.name,
        "travel_date": journey.travel_date,
        "status": journey.status,
        "monitoring_state": journey.monitoring_state,
        "last_monitored_at": journey.last_monitored_at,
        "created_at": journey.created_at,
        "updated_at": journey.updated_at,
        "leg_count": len(legs),
        "connection_count": max(0, len(legs) - 1),
        "route_label": route_label,
        "departure_time": departure,
        "arrival_time": arrival,
        "delay_minutes": max(delays) if delays else None,
        "worst_risk": worst_risk,
        "worst_risk_score": worst_score,
        "worst_risk_label": RISK_LABELS.get(worst_risk, "Unverified"),
        "simulated": (
            all(not runtime.is_live for runtime in runtimes) if runtimes else True
        ),
        "transfer_profile": profile_brief(profile, profile_origin),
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
    if not runtimes or all(not runtime.is_live for runtime in runtimes):
        provider_note = (
            "All train information is simulated demonstration data, not live railway data."
        )
    elif all(runtime.is_live for runtime in runtimes):
        provider_note = (
            "Train information comes from the configured live provider. Check source "
            "update time and freshness before travel."
        )
    else:
        provider_note = (
            "This journey mixes live provider data and simulated train data. Check the "
            "data source shown on each leg before travel."
        )
    summary.update(
        {
            "notes": journey.notes,
            "connections": [analysis_out(analysis) for analysis in analyses],
            "provider_note": provider_note,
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
