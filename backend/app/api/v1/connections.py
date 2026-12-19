from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID

from fastapi import APIRouter

from app.api.deps import CurrentUser, DbSession
from app.api.serializers import analysis_out, journey_summary
from app.core.constants import RiskLevel
from app.core.errors import NotFoundError
from app.models import Journey, TransferProfile
from app.schemas.connection import (
    AlternativesOut,
    AnalyzeConnectionRequest,
    AnalyzeConnectionResponse,
    JourneyRiskOut,
)
from app.schemas.personalisation import (
    CompareConnectionsRequest,
    CompareConnectionsResponse,
    ComparedPassengerOut,
)
from app.services.journeys import get_journey
from app.services.monitor import latest_analyses, refresh_journey
from app.services.personalisation import resolve_requirements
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
        personalisation={
            "source": "manual_request",
            "walking_origin": "manual_estimate",
            "boarding_origin": "request_or_default",
            "safety_origin": "request_or_default",
            "explanation": [
                "Values were supplied directly in the analysis request. Each component is "
                "counted once: walking + boarding allowance + safety buffer."
            ],
        },
    )
    assessment = evaluate_connection(context, thresholds)
    calc = assessment.breakdown.get("calculation", {}) or {}
    tolerance = assessment.breakdown.get("delay_tolerance", {}) or {}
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
        "walking_requirement_minutes": assessment.transfer_minutes,
        "boarding_allowance_minutes": assessment.boarding_cutoff_minutes,
        "personalised_required_minutes": calc.get("personalised_required_minutes"),
        "remaining_margin_minutes": assessment.connection_buffer_minutes,
        "additional_delay_tolerance_minutes": tolerance.get(
            "additional_delay_tolerance_minutes", 0.0
        ),
        "delay_tolerance_before_high_risk_minutes": tolerance.get(
            "delay_tolerance_before_high_risk_minutes", 0.0
        ),
        "uncertainty_minutes": assessment.uncertainty_minutes,
        "data_freshness_seconds": assessment.data_freshness_seconds,
        "is_data_stale": assessment.is_data_stale,
        "reasons": assessment.reasons,
        "recommended_action": assessment.recommended_action,
        "breakdown": assessment.breakdown,
        "thresholds": assessment.thresholds,
    }


@router.post("/connections/compare", response_model=CompareConnectionsResponse)
def compare_connections(payload: CompareConnectionsRequest) -> dict:
    """Evaluate the same connection for several passenger profiles.

    Every passenger result comes from the real deterministic risk engine. The
    timetable, incoming delay and onward departure are identical; only the
    personal transfer requirements differ.
    """
    now = datetime.now(UTC)
    thresholds = thresholds_from_settings()
    captured_at = payload.data_captured_at or now
    estimated_arrival = payload.first_train_scheduled_arrival + timedelta(
        minutes=payload.first_delay_minutes
    )
    connecting_departure = payload.connecting_scheduled_departure + timedelta(
        minutes=payload.connecting_delay_minutes
    )
    available = (connecting_departure - estimated_arrival).total_seconds() / 60.0
    passengers: list[dict] = []
    formula: dict[str, str] = {}

    for passenger in payload.passengers:
        transient = TransferProfile(
            name=passenger.label,
            profile_type=passenger.profile_type,
            walking_minutes=passenger.walking_minutes,
            boarding_allowance_minutes=passenger.boarding_allowance_minutes,
            safety_buffer_minutes=passenger.safety_buffer_minutes,
            has_children=passenger.has_children,
            travelling_with_elderly=passenger.travelling_with_elderly,
            heavy_luggage=passenger.heavy_luggage,
            reduced_mobility=passenger.reduced_mobility,
            wheelchair_assistance=passenger.wheelchair_assistance,
            notes=passenger.notes,
        )
        requirements = resolve_requirements(
            profile=transient,
            provider_walking_minutes=None,
            provider_transfer_source="profile_walking_estimate",
            user_safety_buffer_minutes=None,
        )
        personalisation = requirements.to_dict()
        personalisation["profile_origin"] = "comparison"
        context = ConnectionRiskContext(
            first_train_number=payload.first_train_number,
            connecting_train_number=payload.connecting_train_number,
            interchange_station_code=payload.interchange_station_code,
            interchange_station_name=payload.interchange_station_name,
            first_train_scheduled_arrival=payload.first_train_scheduled_arrival,
            first_train_estimated_arrival=estimated_arrival,
            connecting_scheduled_departure=connecting_departure,
            boarding_cutoff_minutes=requirements.boarding_allowance_minutes,
            platform_transfer_minutes=requirements.walking_minutes,
            transfer_source=requirements.walking_source,
            safety_buffer_minutes=requirements.safety_buffer_minutes,
            from_platform=payload.from_platform,
            to_platform=payload.to_platform,
            data_captured_at=captured_at,
            data_source=payload.data_source,
            is_live=payload.is_live,
            provider_confidence=payload.provider_confidence,
            now=now,
            personalisation=personalisation,
        )
        assessment = evaluate_connection(context, thresholds)
        if not formula:
            formula = dict(assessment.breakdown.get("formula", {}))
        calc = assessment.breakdown.get("calculation", {}) or {}
        tolerance = assessment.breakdown.get("delay_tolerance", {}) or {}
        passengers.append(
            ComparedPassengerOut(
                label=passenger.label,
                profile_type=passenger.profile_type,
                walking_requirement_minutes=calc.get(
                    "walking_requirement_minutes", assessment.transfer_minutes
                ),
                boarding_allowance_minutes=float(requirements.boarding_allowance_minutes),
                safety_buffer_minutes=float(requirements.safety_buffer_minutes),
                available_transfer_minutes=assessment.available_transfer_minutes,
                personalised_required_minutes=calc.get("personalised_required_minutes"),
                remaining_margin_minutes=assessment.connection_buffer_minutes,
                additional_delay_tolerance_minutes=tolerance.get(
                    "additional_delay_tolerance_minutes", 0.0
                ),
                delay_tolerance_before_high_risk_minutes=tolerance.get(
                    "delay_tolerance_before_high_risk_minutes", 0.0
                ),
                risk_level=assessment.risk_level.value,
                risk_score=assessment.risk_score,
                feasibility=assessment.feasibility.value,
                confidence=assessment.confidence.value,
                reasons=assessment.reasons,
                recommended_action=assessment.recommended_action,
                personalisation=personalisation,
                breakdown=assessment.breakdown,
                thresholds=assessment.thresholds,
            ).model_dump()
        )

    return {
        "first_train_number": payload.first_train_number,
        "connecting_train_number": payload.connecting_train_number,
        "interchange_station_code": payload.interchange_station_code,
        "interchange_station_name": payload.interchange_station_name,
        "scheduled_arrival": payload.first_train_scheduled_arrival,
        "estimated_arrival": estimated_arrival,
        "delay_minutes": payload.first_delay_minutes,
        "connecting_departure": connecting_departure,
        "available_transfer_minutes": round(available, 1),
        "data_source": payload.data_source,
        "is_live": payload.is_live,
        "data_captured_at": captured_at,
        "formula": formula,
        "passengers": passengers,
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
