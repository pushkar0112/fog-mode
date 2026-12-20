"""Smart Boarding Navigator data: deterministic formation, AC 3 Tier layout, booking.

All train formation and coach layout data is clearly illustrative/simulated for
the Fog Mode demo. It is never presented as the real formation or platform
stopping position of a live train.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session

from app.core.constants import NotificationSeverity, NotificationType
from app.core.errors import AppError, ConflictError, NotFoundError
from app.models import Journey, JourneyLeg, Train, User
from app.services.notifications.service import NotificationService

AC_3_TIER_LAYOUT_NAME = "ac_3_tier_lhb_64"
AC_3_TIER_BERTH_COUNT = 64
AC_3_TIER_BAYS = 8

SUPPORTED_CLASSES: dict[str, dict[str, Any]] = {
    "3A": {
        "code": "3A",
        "name": "AC 3 Tier",
        "layout": AC_3_TIER_LAYOUT_NAME,
        "berth_count": AC_3_TIER_BERTH_COUNT,
        "coach_labels": ["B1", "B2", "B3", "B4"],
        "description": (
            "Illustrative 64-berth AC 3 Tier coach: 8 bays of 6 berths plus 8 side "
            "lower/upper pairs."
        ),
    }
}

_LEVELS = ("lower", "middle", "upper")
_LEVEL_SHORT = {"lower": "L", "middle": "M", "upper": "U"}


def ac_3_tier_layout() -> dict[str, Any]:
    """Return the data-driven AC 3 Tier berth map and an illustrative entrance path."""
    berths: list[dict[str, Any]] = []
    for number in range(1, AC_3_TIER_BERTH_COUNT + 1):
        group = (number - 1) // 8
        position = (number - 1) % 8
        bay = group + 1
        bay_x = round(-5.25 + group * 1.5, 3)
        if position < 6:
            stack = position // 3
            level_index = position % 3
            level = _LEVELS[level_index]
            side = "window-left" if stack == 0 else "window-right"
            z = -0.72 if stack == 0 else 0.72
            y = round(0.42 + level_index * 0.78, 3)
            berth_kind = "bay"
        else:
            level = "lower" if position == 6 else "upper"
            side = "side"
            z = 1.32
            y = 0.42 if level == "lower" else 2.0
            berth_kind = "side"
        berths.append(
            {
                "number": number,
                "label": f"Berth {number} · {level.capitalize()}",
                "kind": berth_kind,
                "bay": bay,
                "side": side,
                "level": level,
                "short_code": f"{number}{_LEVEL_SHORT[level]}",
                "position": {"x": bay_x, "y": y, "z": z},
            }
        )
    return {
        "scheme": AC_3_TIER_LAYOUT_NAME,
        "name": "AC 3 Tier (illustrative LHB-style 64 berths)",
        "is_illustrative": True,
        "note": (
            "Coach layout is a clearly simulated 64-berth AC 3 Tier scheme (8 bays of 6 "
            "berths plus 8 side lower/upper pairs). It is not a verified layout of a "
            "specific real coach."
        ),
        "bays": AC_3_TIER_BAYS,
        "berth_count": AC_3_TIER_BERTH_COUNT,
        "coach_dimensions": {"length": 16.0, "width": 3.4, "height": 2.8},
        "door": {"x": -7.6, "z": 0.0, "side": "left"},
        "berths": berths,
    }


def _formation_for_train(train: Train) -> dict[str, Any]:
    """Deterministic illustrative formation derived from the train number."""
    seed = int("".join(ch for ch in train.number if ch.isdigit()) or "0")
    coaches: list[dict[str, Any]] = [
        {
            "id": "loco",
            "kind": "locomotive",
            "label": "Loco",
            "model": "WAP-7 illustrative",
            "travel_class": None,
            "berth_count": None,
            "supported": False,
        }
    ]
    coach_specs = [
        ("B1", "3A"), ("B2", "3A"), ("B3", "3A"), ("B4", "3A"),
        ("A1", "2A"), ("S1", "SL"), ("S2", "SL"), ("PC", "PANTRY"), ("SLR", "GUARD"),
    ]
    rotation = seed % 2
    if rotation:
        coach_specs = coach_specs[:4] + coach_specs[4:][::-1]
    for label, travel_class in coach_specs:
        supported = travel_class in SUPPORTED_CLASSES
        coaches.append(
            {
                "id": label.lower(),
                "kind": "coach",
                "label": label,
                "travel_class": travel_class,
                "model": (
                    "AC 3 Tier illustrative"
                    if supported
                    else "Illustrative coach (unsupported layout)"
                ),
                "berth_count": AC_3_TIER_BERTH_COUNT if supported else None,
                "supported": supported,
            }
        )
    return {
        "train_number": train.number,
        "train_name": train.name,
        "is_illustrative": True,
        "note": (
            "Formation ordering and coach labels are simulated for this demo. They are not "
            "the real train formation and never indicate where a train stops on a platform. "
            "Follow station displays and staff for the real coach position."
        ),
        "vehicles": coaches,
    }


def formation_for_train(train: Train) -> dict[str, Any]:
    return _formation_for_train(train)


def _berth_for(number: int) -> dict[str, Any]:
    for berth in ac_3_tier_layout()["berths"]:
        if berth["number"] == number:
            return berth
    raise AppError("Unknown berth number.", status_code=422, code="invalid_berth")


def validate_booking(travel_class: str, coach: str, berth_number: int) -> tuple[str, str, int]:
    travel_class = travel_class.strip().upper()
    coach = coach.strip().upper()
    if travel_class not in SUPPORTED_CLASSES:
        raise AppError(
            f"Class {travel_class or 'empty'} has no supported interactive layout. "
            "Supported class: 3A (AC 3 Tier).",
            status_code=422,
            code="unsupported_travel_class",
            details={"supported_classes": sorted(SUPPORTED_CLASSES)},
        )
    spec = SUPPORTED_CLASSES[travel_class]
    if coach not in spec["coach_labels"]:
        raise AppError(
            f"Coach {coach or 'empty'} is not an AC 3 Tier coach in this illustrative "
            f"formation. Choose one of {', '.join(spec['coach_labels'])}.",
            status_code=422,
            code="unsupported_coach",
            details={"allowed_coaches": spec["coach_labels"]},
        )
    if not isinstance(berth_number, int) or not (1 <= berth_number <= spec["berth_count"]):
        raise AppError(
            f"Berth number must be between 1 and {spec['berth_count']} for AC 3 Tier.",
            status_code=422,
            code="invalid_berth",
        )
    return travel_class, coach, berth_number


def leg_booking(leg: JourneyLeg) -> dict[str, Any] | None:
    if not (leg.booking_class and leg.booking_coach and leg.booking_seat):
        return None
    try:
        validate_booking(leg.booking_class, leg.booking_coach, leg.booking_seat)
    except AppError:
        return None
    berth = _berth_for(leg.booking_seat)
    return {
        "travel_class": leg.booking_class,
        "travel_class_name": SUPPORTED_CLASSES[leg.booking_class]["name"],
        "coach": leg.booking_coach,
        "berth_number": leg.booking_seat,
        "berth": berth,
        "booking_reference": leg.booking_reference,
        "boarding_confirmed_at": leg.boarding_confirmed_at,
        "status": "confirmed" if leg.boarding_confirmed_at else "selected",
    }


def leg_boarding_status(leg: JourneyLeg) -> str:
    if leg.boarding_confirmed_at:
        return "confirmed"
    if leg.booking_class or leg.booking_coach or leg.booking_seat:
        return "selected"
    return "not_set"


def leg_boarding_out(leg: JourneyLeg) -> dict[str, Any]:
    formation = formation_for_train(leg.train)
    booking = leg_booking(leg)
    layout = ac_3_tier_layout() if booking is not None else None
    supported_vehicles = [
        vehicle
        for vehicle in formation["vehicles"]
        if vehicle["kind"] == "coach" and vehicle["supported"]
    ]
    return {
        "leg_id": leg.id,
        "sequence": leg.sequence,
        "train_number": leg.train.number,
        "train_name": leg.train.name,
        "from_station": {
            "code": leg.from_station.code,
            "name": leg.from_station.name,
        },
        "to_station": {"code": leg.to_station.code, "name": leg.to_station.name},
        "service_date": leg.service_date,
        "scheduled_departure": leg.scheduled_departure,
        "platform_from": None,
        "status": leg_boarding_status(leg),
        "booking": booking,
        "formation": formation,
        "supported_classes": list(SUPPORTED_CLASSES.values()),
        "supported_coaches": [vehicle["label"] for vehicle in supported_vehicles],
        "layout": layout,
        "data_note": (
            "Formation, coach layout and berth positions are illustrative demo data. "
            "Platform stopping positions are never invented."
        ),
    }


def boarding_overview(journey: Journey) -> dict[str, Any]:
    legs = sorted(journey.legs, key=lambda leg: leg.sequence)
    return {
        "journey_id": journey.id,
        "journey_name": journey.name,
        "travel_date": journey.travel_date,
        "status": journey.status,
        "monitoring_state": journey.monitoring_state,
        "legs": [leg_boarding_out(leg) for leg in legs],
        "supported_classes": list(SUPPORTED_CLASSES.values()),
        "data_note": (
            "All formations, coaches, berths and paths are illustrative demo data, not "
            "real train or platform positions. Check official displays and coach indicators."
        ),
    }


def _owned_leg(journey: Journey, leg_id: uuid.UUID) -> JourneyLeg:
    leg = next((item for item in journey.legs if item.id == leg_id), None)
    if leg is None:
        raise NotFoundError("Journey leg not found.", code="journey_leg_not_found")
    return leg


def set_leg_booking(
    db: Session,
    journey: Journey,
    leg_id: uuid.UUID,
    *,
    travel_class: str,
    coach: str,
    berth_number: int,
) -> Journey:
    if journey.status != "active":
        raise ConflictError(
            "Booking details can be edited only on an active journey.",
            code="journey_not_active",
        )
    leg = _owned_leg(journey, leg_id)
    normalised_class, normalised_coach, berth = validate_booking(
        travel_class, coach, berth_number
    )
    changed = (
        leg.booking_class != normalised_class
        or leg.booking_coach != normalised_coach
        or leg.booking_seat != berth
    )
    leg.booking_class = normalised_class
    leg.booking_coach = normalised_coach
    leg.booking_seat = berth
    if changed:
        # A changed booking must be confirmed again.
        leg.boarding_confirmed_at = None
    db.commit()
    db.refresh(journey)
    return journey


def confirm_leg_boarding(
    db: Session,
    journey: Journey,
    user: User,
    leg_id: uuid.UUID,
    *,
    confirm: bool,
    now: datetime | None = None,
) -> tuple[Journey, int]:
    if not confirm:
        raise AppError(
            "Explicit confirmation is required before boarding can be confirmed.",
            status_code=422,
            code="confirmation_required",
        )
    now = now or datetime.now(UTC)
    if journey.status != "active":
        raise ConflictError(
            "Boarding can be confirmed only on an active journey.",
            code="journey_not_active",
        )
    leg = _owned_leg(journey, leg_id)
    if leg_booking(leg) is None:
        raise AppError(
            "Select a valid coach and berth before confirming boarding.",
            status_code=422,
            code="booking_required",
        )
    if leg.boarding_confirmed_at is not None:
        return journey, 0

    leg.boarding_confirmed_at = now
    legs = sorted(journey.legs, key=lambda item: item.sequence)
    is_final_leg = leg.id == legs[-1].id
    if is_final_leg and journey.monitoring_state in {"active", "disrupted"}:
        # Once the passenger has boarded the final train, connection alerts for this
        # journey are obsolete. Stop background polling and risk-change alerts.
        journey.monitoring_state = "completed"

    booking = leg_booking(leg)
    assert booking is not None
    notification = NotificationService(db).create(
        user=user,
        journey=journey,
        notification_type=NotificationType.JOURNEY,
        severity=NotificationSeverity.INFO,
        title=f"Boarding confirmed · {leg.train.number} · {booking['coach']}",
        message=(
            f"Boarding confirmed for {leg.train.number} {leg.train.name} at "
            f"{leg.from_station.code}. Coach {booking['coach']}, berth "
            f"{booking['berth_number']} ({booking['berth']['level']}). "
            "Obsolete connection alerts for this journey are now suppressed."
            + (" Background monitoring is complete." if is_final_leg else "")
        ),
        dedupe_key=f"boarding-confirmed:{journey.id}:{leg.id}",
        payload={
            "leg_id": str(leg.id),
            "train_number": leg.train.number,
            "travel_class": booking["travel_class"],
            "coach": booking["coach"],
            "berth_number": booking["berth_number"],
            "monitoring_state": journey.monitoring_state,
            "illustrative": True,
        },
    )
    notifications_created = 1 if notification is not None else 0
    db.commit()
    db.refresh(journey)
    return journey, notifications_created
