"""Intelligent Rescue Mode: personalised alternative recovery and replanning.

Rescue Mode activates automatically when a connection is HIGH_RISK or MISSED.
Alternatives are generated only from provider timetables, evaluated with the
same effective passenger requirements as the risk engine, and applied only
after explicit passenger confirmation. Replanning changes the journey's
onward leg, records the obsolete booking details as invalidated, and triggers
a fresh risk evaluation for future background monitoring. It never books a
ticket and never claims seat availability.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.serializers import analysis_out, station_brief, train_summary
from app.core.config import settings
from app.core.constants import (
    NotificationSeverity,
    NotificationType,
    RiskLevel,
    TrainStatus,
    format_ist_time,
)
from app.core.errors import AppError, ConflictError, NotFoundError
from app.models import (
    AlternativeRecommendation,
    ConnectionAnalysis,
    Journey,
    JourneyLeg,
    JourneyReplan,
    User,
)
from app.services.monitor import latest_analyses, refresh_journey
from app.services.notifications.service import NotificationService
from app.services.personalisation import profile_brief, resolve_journey_profile
from app.services.train_data.service import TrainDataService

logger = logging.getLogger(__name__)

TICKET_DISCLAIMER = (
    "Fog Mode checks provider timetables and transfer feasibility only. It does not check "
    "ticket availability, fares, seat or berth availability, or reservations. Before you "
    "travel, confirm the train is running and buy a valid ticket through the official "
    "railway booking channel. Replanning here changes your Fog Mode journey plan only."
)
TICKET_DISCLAIMER_SHORT = "No ticket availability, fare or booking is checked or claimed."

RESCUE_DATA_NOTE = (
    "Alternatives come from provider timetables. 'Current running status' means fresh "
    "running data was available (simulated or live as labelled on the train status); "
    "'Timetable only' means no current running status was used and the scheduled "
    "timetable is shown. Stale delays are never treated as guaranteed."
)
RESCUE_RULES = [
    "Rescue Mode activates automatically when a connection is high risk or missed.",
    "Feasibility uses your effective walking, boarding and safety requirements.",
    "Ranked by transfer feasibility, destination arrival, waiting time, extra transfers, "
    "mobility fit and data reliability.",
    "A replan is applied only after you confirm it.",
    "Seat, berth and ticket availability are never claimed.",
]

_BOOKING_FIELDS = (
    "booking_class",
    "booking_coach",
    "booking_seat",
    "booking_reference",
    "boarding_confirmed_at",
)


def _risky(analysis: ConnectionAnalysis) -> bool:
    inputs = analysis.inputs or {}
    return analysis.risk_level in {
        RiskLevel.HIGH_RISK.value,
        RiskLevel.MISSED.value,
    } or bool(inputs.get("first_train_cancelled") or inputs.get("connecting_train_cancelled"))


def _alternative_extras(alternative: AlternativeRecommendation) -> dict[str, Any]:
    return {
        "walking_requirement_minutes": alternative.walking_requirement_minutes,
        "boarding_allowance_minutes": alternative.boarding_allowance_minutes,
        "safety_buffer_minutes": alternative.safety_buffer_minutes,
        "personalised_required_minutes": alternative.personalised_required_minutes,
        "waiting_minutes": alternative.waiting_minutes,
        "additional_transfers": alternative.additional_transfers or 0,
        "data_basis": alternative.data_basis or "timetable_only",
        "booking_verification_required": True,
    }


def replan_out(replan: JourneyReplan) -> dict[str, Any]:
    return {
        "id": replan.id,
        "journey_id": replan.journey_id,
        "analysis_id": replan.analysis_id,
        "alternative_train": train_summary(replan.alternative_train),
        "from_station": station_brief(replan.from_station),
        "to_station": station_brief(replan.to_station),
        "service_date": replan.service_date,
        "scheduled_departure": replan.scheduled_departure,
        "scheduled_arrival": replan.scheduled_arrival,
        "status": replan.status,
        "reason": replan.reason,
        "previous_onward": replan.previous_onward or {},
        "invalidated_booking": replan.invalidated_booking or {},
        "confirmed_at": replan.confirmed_at,
        "ticket_disclaimer": TICKET_DISCLAIMER,
    }


def latest_replan(db: Session, journey_id) -> JourneyReplan | None:
    return db.scalar(
        select(JourneyReplan)
        .where(JourneyReplan.journey_id == journey_id)
        .order_by(JourneyReplan.confirmed_at.desc(), JourneyReplan.created_at.desc())
        .limit(1)
    )


def _message_for(analysis: ConnectionAnalysis) -> tuple[str, bool]:
    """Return an honest availability message and whether provider data existed."""
    inputs = analysis.inputs or {}
    stored = inputs.get("alternatives_message")
    alternatives = sorted(analysis.alternatives, key=lambda item: item.rank)
    if stored:
        provider_available = not any(
            phrase in stored
            for phrase in (
                "provider data is unavailable",
                "cannot be evaluated",
                "No other services",
            )
        )
        return str(stored), provider_available
    if alternatives:
        return (
            f"{len(alternatives)} feasible alternative(s) found. Ranked for your saved "
            "transfer requirements.",
            True,
        )
    return (
        "No feasible alternative is available for this connection with your current "
        "requirements. Fog Mode does not invent trains or seat availability.",
        False,
    )


def build_rescue_state(
    db: Session, journey: Journey, user: User, *, now: datetime | None = None
) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    analyses = latest_analyses(db, journey.id)
    if not analyses and len(journey.legs) > 1:
        refresh_journey(db, journey, user=user, now=now, notify=False, commit=True)
        analyses = latest_analyses(db, journey.id)
    profile, origin = resolve_journey_profile(db, journey, user)
    replan = latest_replan(db, journey.id)
    risky = [analysis for analysis in analyses if _risky(analysis)]

    connections: list[dict[str, Any]] = []
    for analysis in risky:
        message, provider_available = _message_for(analysis)
        serialized = analysis_out(analysis)
        for alternative_payload, alternative in zip(
            serialized["alternatives"],
            sorted(analysis.alternatives, key=lambda item: item.rank),
            strict=False,
        ):
            alternative_payload.update(_alternative_extras(alternative))
            alternative_payload["can_replan"] = journey.status == "active"
        connections.append(
            {
                "analysis": serialized,
                "message": message,
                "status": "needs_rescue",
                "provider_available": provider_available,
            }
        )

    activated = bool(risky)
    if activated:
        worst = next(
            (
                analysis
                for analysis in sorted(
                    risky,
                    key=lambda item: {"missed": 0, "high_risk": 1}.get(item.risk_level, 2),
                )
            ),
            risky[0],
        )
        interchange = worst.from_leg.to_station
        headline = (
            f"Rescue Mode active: connection at {interchange.code} is "
            f"{worst.risk_level.replace('_', ' ')}"
        )
        total_alternatives = sum(len(item["analysis"]["alternatives"]) for item in connections)
        if total_alternatives:
            summary = (
                f"{total_alternatives} feasible alternative service(s) found for your "
                "requirements. Compare them and confirm before changing your plan."
            )
        else:
            summary = (
                "No feasible alternative is available from the provider timetable right now. "
                "Fog Mode does not invent a rescue option; check again after fresh data arrives."
            )
    elif replan is not None:
        headline = "Recovery applied"
        summary = (
            f"Your journey now uses {replan.alternative_train.number} from "
            f"{replan.from_station.code} to {replan.to_station.code}. Obsolete booking details "
            "were invalidated. Verify ticket availability separately."
        )
    else:
        headline = "No rescue needed"
        summary = (
            "Rescue Mode activates automatically if a connection becomes high risk or missed. "
            + (
                "This journey has no transfer connections."
                if len(journey.legs) <= 1
                else "All current connections are within your saved requirements."
            )
        )

    return {
        "journey_id": journey.id,
        "journey_name": journey.name,
        "generated_at": analyses[0].created_at if analyses else now,
        "activated": activated,
        "headline": headline,
        "summary": summary,
        "monitoring_state": journey.monitoring_state,
        "profile": profile_brief(profile, origin),
        "requirements_source": str(origin),
        "connections": connections,
        "active_replan": replan_out(replan) if replan is not None else None,
        "ticket_disclaimer": TICKET_DISCLAIMER,
        "ticket_disclaimer_short": TICKET_DISCLAIMER_SHORT,
        "data_note": RESCUE_DATA_NOTE,
        "rules": RESCUE_RULES,
    }


def _snapshot_onward_leg(leg: JourneyLeg) -> dict[str, Any]:
    snapshot: dict[str, Any] = {
        "leg_id": str(leg.id),
        "sequence": leg.sequence,
        "train_number": leg.train.number,
        "train_name": leg.train.name,
        "from_station_code": leg.from_station.code,
        "to_station_code": leg.to_station.code,
        "service_date": leg.service_date.isoformat(),
        "scheduled_departure": leg.scheduled_departure.isoformat(),
        "scheduled_arrival": leg.scheduled_arrival.isoformat(),
    }
    return snapshot


def _invalidate_booking_details(leg: JourneyLeg) -> dict[str, Any]:
    """Clear any booking details attached to the replaced leg and record them."""
    cleared: dict[str, Any] = {}
    for field in _BOOKING_FIELDS:
        if hasattr(type(leg), field):
            value = getattr(leg, field, None)
            if value is not None:
                cleared[field] = (
                    value.isoformat() if isinstance(value, datetime) else value
                )
                setattr(leg, field, None)
    return {
        "status": "invalidated" if cleared else "none_on_record",
        "cleared_booking_fields": cleared,
        "message": (
            "Booking details held for the replaced train were cleared and must not be used."
            if cleared
            else "No booking details were stored on the replaced leg. Any ticket held "
            "for the replaced train is no longer valid for the new plan."
        ),
    }


def confirm_replan(
    db: Session,
    journey: Journey,
    user: User,
    analysis_id,
    alternative_id,
    *,
    confirm: bool,
    now: datetime | None = None,
) -> tuple[JourneyReplan, int]:
    if not confirm:
        raise AppError(
            "Explicit confirmation is required before replanning.",
            status_code=422,
            code="confirmation_required",
        )
    now = now or datetime.now(UTC)

    analysis = db.get(ConnectionAnalysis, analysis_id)
    if analysis is None or analysis.journey_id != journey.id:
        raise NotFoundError("Connection analysis not found.", code="analysis_not_found")
    alternative = db.get(AlternativeRecommendation, alternative_id)
    if alternative is None or alternative.analysis_id != analysis.id:
        raise NotFoundError("Alternative recommendation not found.", code="alternative_not_found")

    if journey.status != "active":
        raise ConflictError(
            "Only an active journey can be replanned.", code="journey_not_active"
        )
    latest = latest_analyses(db, journey.id)
    current = next(
        (
            item
            for item in latest
            if item.from_leg_id == analysis.from_leg_id
            and item.to_leg_id == analysis.to_leg_id
        ),
        None,
    )
    if current is None or current.id != analysis.id:
        raise ConflictError(
            "This connection analysis is out of date. Refresh Rescue Mode and choose again.",
            code="analysis_stale",
        )
    if not _risky(analysis):
        raise ConflictError(
            "This connection no longer needs rescue. Refresh to see the latest assessment.",
            code="rescue_not_required",
        )

    legs = sorted(journey.legs, key=lambda leg: leg.sequence)
    from_leg = next((leg for leg in legs if leg.id == analysis.from_leg_id), None)
    to_leg = next((leg for leg in legs if leg.id == analysis.to_leg_id), None)
    if (
        from_leg is None
        or to_leg is None
        or to_leg.sequence != from_leg.sequence + 1
    ):
        raise ConflictError(
            "The journey legs changed. Refresh Rescue Mode and choose again.",
            code="journey_legs_changed",
        )

    # Freshness guard: a recommendation generated from running status must be
    # confirmed while that analysis is still fresh. Timetable-only candidates
    # carry no running-status assumption, but the first train's arrival still
    # has to be current.
    stale_after = int(getattr(settings, "railradar_stale_after_seconds", 900) or 900)
    analysis_age = (now - analysis.created_at).total_seconds()
    if analysis_age > stale_after:
        raise ConflictError(
            "This recommendation is too old to apply safely. Refresh status first.",
            code="analysis_stale",
        )

    data_service = TrainDataService(db)
    from_runtime = data_service.status_for_leg(from_leg, now=now)
    if (
        from_runtime.estimated_arrival is None
        or from_runtime.is_stale
        or from_runtime.is_cancelled
    ):
        raise ConflictError(
            "The first train's arrival is not current, so the transfer cannot be confirmed. "
            "Refresh when fresh data is available.",
            code="rescue_source_unavailable",
        )

    alt_departure = alternative.estimated_departure or alternative.scheduled_departure
    available = (
        alt_departure - from_runtime.estimated_arrival
    ).total_seconds() / 60.0
    required = alternative.personalised_required_minutes
    if required is None and alternative.transfer_buffer_minutes is not None:
        required = available - alternative.transfer_buffer_minutes
    if required is None:
        raise ConflictError(
            "Transfer requirement for this alternative is unknown. Refresh Rescue Mode.",
            code="alternative_unverified",
        )
    buffer = available - float(required)
    if buffer < 0 or alternative.feasibility not in {"feasible", "marginal"}:
        raise ConflictError(
            "This train no longer leaves enough transfer time for your requirements. "
            "Refresh Rescue Mode for current alternatives.",
            code="alternative_not_reachable",
        )

    new_train = alternative.train
    if new_train is None:
        raise ConflictError(
            "The alternative train record is unavailable. Refresh Rescue Mode.",
            code="alternative_train_unavailable",
        )

    # Ensure the alternative still serves the same interchanges and was not
    # cancelled in the meantime.
    status = data_service.provider.get_running_status(
        new_train.number, alternative.service_date, now=now
    )
    if status is not None and status.status is TrainStatus.CANCELLED:
        raise ConflictError(
            f"{new_train.number} is now reported cancelled. Refresh Rescue Mode.",
            code="alternative_cancelled",
        )

    previous_onward = _snapshot_onward_leg(to_leg)
    invalidated_booking = _invalidate_booking_details(to_leg)

    to_leg.train_id = new_train.id
    to_leg.from_station_id = alternative.from_station_id
    to_leg.to_station_id = alternative.to_station_id
    to_leg.service_date = alternative.service_date
    to_leg.scheduled_departure = alternative.scheduled_departure
    to_leg.scheduled_arrival = alternative.scheduled_arrival
    db.flush()
    db.expire(to_leg, ["train", "from_station", "to_station"])

    replan = JourneyReplan(
        journey_id=journey.id,
        analysis_id=analysis.id,
        from_leg_id=from_leg.id,
        to_leg_id=to_leg.id,
        alternative_train_id=new_train.id,
        from_station_id=alternative.from_station_id,
        to_station_id=alternative.to_station_id,
        service_date=alternative.service_date,
        scheduled_departure=alternative.scheduled_departure,
        scheduled_arrival=alternative.scheduled_arrival,
        status="confirmed",
        reason=(
            f"Passenger confirmed replan from {previous_onward['train_number']} to "
            f"{new_train.number} with a {buffer:+.0f} min personalised buffer."
        ),
        previous_onward=previous_onward,
        invalidated_booking=invalidated_booking,
        confirmed_at=now,
    )
    db.add(replan)
    db.flush()

    # Refresh the journey so risk, alternatives, monitoring state and future
    # background polling all target the replacement train.
    result = refresh_journey(db, journey, user=user, now=now, notify=True, commit=False)
    notifications_created = len(result.notifications)

    new_analysis = next(
        (
            item
            for item in result.analyses
            if item.from_leg_id == from_leg.id and item.to_leg_id == to_leg.id
        ),
        result.analyses[0] if result.analyses else None,
    )
    replan_notification = NotificationService(db).create(
        user=user,
        journey=journey,
        analysis=new_analysis,
        notification_type=NotificationType.JOURNEY,
        severity=NotificationSeverity.INFO,
        title=f"Journey replanned to {new_train.number}",
        message=(
            f"Rescue Mode moved your onward leg from {previous_onward['train_number']} to "
            f"{new_train.number} ({new_train.name}) departing {alternative.from_station.code} "
            f"at {format_ist_time(alternative.scheduled_departure)} IST. "
            + (
                "Old booking details were invalidated. "
                if invalidated_booking.get("cleared_booking_fields")
                else "Any booking for the replaced train is no longer valid. "
            )
            + "Ticket availability was not checked; verify and book separately."
        ),
        dedupe_key=f"replan:{replan.id}",
        payload={
            "replan_id": str(replan.id),
            "previous_train_number": previous_onward["train_number"],
            "new_train_number": new_train.number,
            "new_scheduled_departure": alternative.scheduled_departure.isoformat(),
            "invalidated_booking": invalidated_booking,
            "ticket_booking_checked": False,
            "simulated": not new_train.data_source == "live",
        },
    )
    if replan_notification is not None:
        notifications_created += 1

    db.commit()
    db.refresh(replan)
    logger.info(
        "journey_replanned",
        extra={
            "journey_id": str(journey.id),
            "replan_id": str(replan.id),
            "new_train": new_train.number,
            "buffer_minutes": buffer,
        },
    )
    return replan, notifications_created
