from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter

from app.api.deps import CurrentUser, DbSession
from app.api.serializers import analysis_out, journey_summary
from app.core.constants import RiskLevel
from app.core.errors import NotFoundError
from app.models import Journey
from app.schemas.connection import (
    AlternativesOut,
    AnalyzeConnectionRequest,
    AnalyzeConnectionResponse,
    JourneyRiskOut,
)
from app.services.journeys import get_journey
from app.services.monitor import latest_analyses, refresh_journey
from app.services.risk_engine.engine import evaluate_connection, thresholds_from_settings
from app.services.risk_engine.types import ConnectionRiskContext

router = APIRouter(tags=["connections"])

RISK_ORDER = [
    RiskLevel.MISSED,
    RiskLevel.HIGH_RISK,
    RiskLevel.CAUTION,
    RiskLevel.UNKNOWN,
    RiskLevel.SAFE,
]


def _owned_journey(db, user, journey_id: UUID) -> Journey:
    journey = get_journey(db, journey_id)
    if journey.user_id != user.id:
        raise NotFoundError("Journey not found.", code="journey_not_found")
    return journey


def _analyses(db, journey: Journey):
    analyses = latest_analyses(db, journey.id)
    if not analyses and len(journey.legs) > 1:
        refresh_journey(db, journey, user=journey.user, commit=True)
        analyses = latest_analyses(db, journey.id)
    return analyses


@router.post("/connections/analyze", response_model=AnalyzeConnectionResponse)
def analyze_connection(payload: AnalyzeConnectionRequest) -> dict:
    thresholds = thresholds_from_settings()
    cutoff = (
        payload.boarding_cutoff_minutes
        if payload.boarding_cutoff_minutes is not None
        else thresholds.boarding_cutoff_minutes
    )
    safety = (
        payload.safety_buffer_minutes
        if payload.safety_buffer_minutes is not None
        else thresholds.safety_buffer_minutes
    )
    context = ConnectionRiskContext(
        first_train_number=payload.first_train_number,
        connecting_train_number=payload.connecting_train_number,
        interchange_station_code=payload.interchange_station_code,
        interchange_station_name=payload.interchange_station_name,
        first_train_scheduled_arrival=payload.first_train_scheduled_arrival,
        first_train_estimated_arrival=payload.first_train_estimated_arrival,
        connecting_scheduled_departure=payload.connecting_scheduled_departure,
        boarding_cutoff_minutes=cutoff,
        platform_transfer_minutes=payload.platform_transfer_minutes,
        transfer_source=payload.transfer_source,
        safety_buffer_minutes=safety,
        from_platform=payload.from_platform,
        to_platform=payload.to_platform,
        data_captured_at=payload.data_captured_at,
        data_source=payload.data_source,
        is_live=payload.is_live,
        provider_confidence=payload.provider_confidence,
        first_train_cancelled=payload.first_train_cancelled,
        connecting_train_cancelled=payload.connecting_train_cancelled,
        now=datetime.now(UTC),
    )
    assessment = evaluate_connection(context, thresholds)
    return {
        "risk_level": assessment.risk_level.value,
        "risk_score": assessment.risk_score,
        "feasibility": assessment.feasibility.value,
        "confidence": assessment.confidence.value,
        "confidence_score": assessment.confidence_score,
        "connection_buffer_minutes": assessment.connection_buffer_minutes,
        "available_transfer_minutes": assessment.available_transfer_minutes,
        "required_transfer_minutes": assessment.required_transfer_minutes,
        "usable_transfer_minutes": assessment.usable_transfer_minutes,
        "boarding_cutoff_minutes": assessment.boarding_cutoff_minutes,
        "transfer_minutes": assessment.transfer_minutes,
        "safety_buffer_minutes": assessment.safety_buffer_minutes,
        "uncertainty_minutes": assessment.uncertainty_minutes,
        "data_freshness_seconds": assessment.data_freshness_seconds,
        "is_data_stale": assessment.is_data_stale,
        "reasons": assessment.reasons,
        "recommended_action": assessment.recommended_action,
        "breakdown": assessment.breakdown,
        "thresholds": assessment.thresholds,
    }


@router.get("/journeys/{journey_id}/risk", response_model=JourneyRiskOut)
def journey_risk(db: DbSession, user: CurrentUser, journey_id: UUID) -> dict:
    journey = _owned_journey(db, user, journey_id)
    analyses = _analyses(db, journey)
    summary = None
    if analyses:
        risk_levels = {analysis.risk_level for analysis in analyses}
        worst = RiskLevel.SAFE.value
        worst_score = 0
        for analysis in analyses:
            from app.core.constants import RISK_SEVERITY

            if RISK_SEVERITY.get(analysis.risk_level, 0) > RISK_SEVERITY.get(worst, 0):
                worst = analysis.risk_level
                worst_score = analysis.risk_score
        if all(level == RiskLevel.SAFE.value for level in risk_levels):
            recommendation = (
                "All connections are currently feasible. Recheck status before arrival."
            )
        else:
            first_risky = next(
                (analysis for analysis in analyses if analysis.risk_level != RiskLevel.SAFE.value),
                analyses[0],
            )
            recommendation = first_risky.recommended_action
        live_flags = [
            bool((analysis.inputs or {}).get("is_live", False)) for analysis in analyses
        ]
        sources = {
            str((analysis.inputs or {}).get("data_source", "simulated"))
            for analysis in analyses
        }
        data_source = next(iter(sources)) if len(sources) == 1 else "mixed"
        is_live = all(live_flags)
        simulated = all(not flag for flag in live_flags)
    else:
        summary = journey_summary(db, journey, analyses=[], now=datetime.now(UTC))
        worst = summary["worst_risk"]
        worst_score = summary["worst_risk_score"]
        leg_data = summary["legs"]
        leg_sources = {leg["data_source"] for leg in leg_data}
        data_source = next(iter(leg_sources)) if len(leg_sources) == 1 else "mixed"
        is_live = bool(leg_data) and all(leg["is_live"] for leg in leg_data)
        simulated = bool(leg_data) and all(not leg["is_live"] for leg in leg_data)
        if worst == RiskLevel.UNKNOWN.value:
            recommendation = (
                "Train status is unavailable or unverified, so this journey cannot be "
                "confirmed as safe. Refresh when provider data is available."
            )
        elif worst == RiskLevel.SAFE.value and len(journey.legs) <= 1:
            recommendation = (
                "This journey has no transfer points, and its single train status is known."
            )
        else:
            recommendation = (
                "This journey has no analyzed transfers yet. Refresh to evaluate connection risk."
            )

    return {
        "journey_id": journey.id,
        "journey_name": journey.name,
        "travel_date": journey.travel_date,
        "generated_at": analyses[0].created_at if analyses else datetime.now(UTC),
        "worst_risk": worst,
        "worst_risk_score": worst_score,
        "data_source": data_source,
        "is_live": is_live,
        "simulated": simulated,
        "connections": [analysis_out(analysis) for analysis in analyses],
        "overall_recommendation": recommendation,
    }


@router.get("/journeys/{journey_id}/alternatives", response_model=AlternativesOut)
def journey_alternatives(db: DbSession, user: CurrentUser, journey_id: UUID) -> dict:
    journey = _owned_journey(db, user, journey_id)
    analyses = _analyses(db, journey)
    risky = [
        analysis
        for analysis in analyses
        if analysis.risk_level in {RiskLevel.HIGH_RISK.value, RiskLevel.MISSED.value}
    ]
    alternatives_found = any(analysis.alternatives for analysis in risky)
    if not risky:
        message = (
            "No high-risk or missed connections right now. Alternatives are only generated "
            "when a connection is at risk."
        )
    else:
        live_flags = [
            bool((analysis.inputs or {}).get("is_live", False))
            for analysis in risky
            for _ in analysis.alternatives
        ] or [
            bool((analysis.inputs or {}).get("is_live", False)) for analysis in risky
        ]
        source_phrase = (
            "live provider timetables"
            if all(live_flags)
            else "simulated timetables"
            if all(not flag for flag in live_flags)
            else "provider timetables"
        )
        if not alternatives_found:
            message = (
                "No feasible alternative was found for the at-risk connection. "
                "Fog Mode does not invent availability when the provider has no suitable "
                f"service in the {source_phrase}."
            )
        else:
            count = sum(len(analysis.alternatives) for analysis in risky)
            message = (
                f"{count} feasible alternative service(s) found from {source_phrase}. "
                "Confirm before changing your booking."
            )

    return {
        "journey_id": journey.id,
        "journey_name": journey.name,
        "generated_at": analyses[0].created_at if analyses else datetime.now(UTC),
        "connections": [analysis_out(analysis) for analysis in risky],
        "available": alternatives_found,
        "message": message,
    }
