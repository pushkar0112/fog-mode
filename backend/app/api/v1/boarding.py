from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter

from app.api.deps import CurrentUser, DbSession
from app.api.serializers import journey_detail
from app.core.errors import NotFoundError
from app.models import Journey
from app.schemas.boarding import (
    BoardingConfirmOut,
    BoardingConfirmRequest,
    BoardingOut,
    BookingSetRequest,
)
from app.services.boarding import boarding_overview, confirm_leg_boarding, set_leg_booking
from app.services.journeys import get_journey

router = APIRouter(prefix="/journeys", tags=["boarding"])


def _owned_journey(db, user, journey_id: UUID) -> Journey:
    journey = get_journey(db, journey_id)
    if journey.user_id != user.id:
        raise NotFoundError("Journey not found.", code="journey_not_found")
    return journey


@router.get("/{journey_id}/boarding", response_model=BoardingOut)
def get_boarding(db: DbSession, user: CurrentUser, journey_id: UUID) -> dict:
    journey = _owned_journey(db, user, journey_id)
    return boarding_overview(journey)


@router.put("/{journey_id}/legs/{leg_id}/booking", response_model=BoardingOut)
def set_booking(
    db: DbSession,
    user: CurrentUser,
    journey_id: UUID,
    leg_id: UUID,
    payload: BookingSetRequest,
) -> dict:
    journey = _owned_journey(db, user, journey_id)
    set_leg_booking(
        db,
        journey,
        leg_id,
        travel_class=payload.travel_class,
        coach=payload.coach,
        berth_number=payload.berth_number,
    )
    db.expire_all()
    journey = _owned_journey(db, user, journey_id)
    return boarding_overview(journey)


@router.post(
    "/{journey_id}/legs/{leg_id}/boarding/confirm", response_model=BoardingConfirmOut
)
def confirm_boarding(
    db: DbSession,
    user: CurrentUser,
    journey_id: UUID,
    leg_id: UUID,
    payload: BoardingConfirmRequest,
) -> dict:
    journey = _owned_journey(db, user, journey_id)
    _, notifications_created = confirm_leg_boarding(
        db, journey, user, leg_id, confirm=payload.confirm
    )
    db.expire_all()
    journey = _owned_journey(db, user, journey_id)
    return {
        "journey": journey_detail(db, journey),
        "boarding": boarding_overview(journey),
        "notifications_created": notifications_created,
    }
