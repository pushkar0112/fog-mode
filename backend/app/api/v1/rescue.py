from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter

from app.api.deps import CurrentUser, DbSession
from app.api.serializers import journey_detail
from app.core.errors import NotFoundError
from app.schemas.rescue import ReplanRequest, ReplanResponseOut, RescueStateOut
from app.services.journeys import get_journey
from app.services.rescue import (
    TICKET_DISCLAIMER,
    build_rescue_state,
    confirm_replan,
    replan_out,
)

router = APIRouter(prefix="/journeys", tags=["rescue"])


def _owned_journey(db, user, journey_id: UUID):
    journey = get_journey(db, journey_id)
    if journey.user_id != user.id:
        raise NotFoundError("Journey not found.", code="journey_not_found")
    return journey


@router.get("/{journey_id}/rescue", response_model=RescueStateOut)
def get_rescue(db: DbSession, user: CurrentUser, journey_id: UUID) -> dict:
    """Return Rescue Mode state, personalised ranked alternatives and replan history."""
    journey = _owned_journey(db, user, journey_id)
    return build_rescue_state(db, journey, user)


@router.post("/{journey_id}/rescue/replan", response_model=ReplanResponseOut)
def replan(
    db: DbSession,
    user: CurrentUser,
    journey_id: UUID,
    payload: ReplanRequest,
) -> dict:
    """Apply a passenger-confirmed alternative and refresh monitoring."""
    journey = _owned_journey(db, user, journey_id)
    replan_record, notifications_created = confirm_replan(
        db,
        journey,
        user,
        payload.analysis_id,
        payload.alternative_id,
        confirm=payload.confirm,
    )
    # Reload journey with updated legs and relations for serialization.
    db.expire_all()
    journey = _owned_journey(db, user, journey_id)
    return {
        "journey": journey_detail(db, journey),
        "replan": replan_out(replan_record),
        "notifications_created": notifications_created,
        "ticket_disclaimer": TICKET_DISCLAIMER,
    }


@router.get("/{journey_id}/rescue/active-replan")
def get_active_replan(db: DbSession, user: CurrentUser, journey_id: UUID) -> dict:
    journey = _owned_journey(db, user, journey_id)
    state = build_rescue_state(db, journey, user)
    return {
        "journey_id": journey.id,
        "active_replan": state["active_replan"],
        "ticket_disclaimer": TICKET_DISCLAIMER,
    }
