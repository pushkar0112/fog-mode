from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Query, Response, status

from app.api.deps import CurrentUser, DbSession
from app.api.serializers import journey_detail, journey_summary
from app.models import Journey, TransferProfile
from app.schemas.journey import (
    JourneyCreate,
    JourneyCreateOut,
    JourneyDetailOut,
    JourneyListOut,
    JourneySummaryOut,
    JourneyUpdate,
)
from app.schemas.personalisation import JourneyProfileAssign
from app.services.journeys import (
    create_journey,
    delete_journey,
    get_journey,
    list_journeys,
    update_journey,
)
from app.services.monitor import latest_analyses, latest_analyses_by_journey, refresh_journey
from app.services.monitoring_scheduler import (
    activate_monitoring,
    pause_monitoring,
    resume_monitoring,
    stop_monitoring,
)
from app.services.personalisation import resolve_journey_profile
from app.services.train_data.service import TrainDataService

router = APIRouter(prefix="/journeys", tags=["journeys"])


def _ensure_analyses(db, journey: Journey):
    analyses = latest_analyses(db, journey.id)
    if not analyses and len(journey.legs) > 1:
        refresh_journey(db, journey, user=journey.user, commit=True)
        analyses = latest_analyses(db, journey.id)
    return analyses


@router.post("", response_model=JourneyCreateOut, status_code=status.HTTP_201_CREATED)
def create(db: DbSession, user: CurrentUser, payload: JourneyCreate) -> dict:
    journey, result = create_journey(db, user, payload)
    return {
        "journey": journey_detail(db, journey),
        "notifications_created": len(result.notifications) + 1,
    }


@router.get("", response_model=JourneyListOut)
def index(
    db: DbSession,
    user: CurrentUser,
    journey_status: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=100),
) -> dict:
    journeys = list_journeys(db, user, status=journey_status, limit=limit)
    analyses_by_journey = latest_analyses_by_journey(db, [journey.id for journey in journeys])
    data_service = TrainDataService(db)
    items = []
    for journey in journeys:
        items.append(
            JourneySummaryOut.model_validate(
                journey_summary(
                    db,
                    journey,
                    analyses=analyses_by_journey.get(journey.id, []),
                    data_service=data_service,
                )
            )
        )
    return {"items": items, "total": len(items)}


@router.get("/{journey_id}", response_model=JourneyDetailOut)
def show(db: DbSession, user: CurrentUser, journey_id: UUID) -> dict:
    journey = get_journey(db, journey_id)
    if journey.user_id != user.id:
        from app.core.errors import NotFoundError

        raise NotFoundError("Journey not found.", code="journey_not_found")
    _ensure_analyses(db, journey)
    return journey_detail(db, journey)


@router.put("/{journey_id}", response_model=JourneyDetailOut)
def update(db: DbSession, user: CurrentUser, journey_id: UUID, payload: JourneyUpdate) -> dict:
    journey = get_journey(db, journey_id)
    if journey.user_id != user.id:
        from app.core.errors import NotFoundError

        raise NotFoundError("Journey not found.", code="journey_not_found")
    journey, _ = update_journey(db, journey, payload)
    _ensure_analyses(db, journey)
    return journey_detail(db, journey)


@router.delete("/{journey_id}", status_code=status.HTTP_204_NO_CONTENT)
def destroy(db: DbSession, user: CurrentUser, journey_id: UUID) -> Response:
    journey = get_journey(db, journey_id)
    if journey.user_id != user.id:
        from app.core.errors import NotFoundError

        raise NotFoundError("Journey not found.", code="journey_not_found")
    delete_journey(db, journey)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{journey_id}/refresh", response_model=JourneyCreateOut)
def refresh(db: DbSession, user: CurrentUser, journey_id: UUID) -> dict:
    journey = get_journey(db, journey_id)
    if journey.user_id != user.id:
        from app.core.errors import NotFoundError

        raise NotFoundError("Journey not found.", code="journey_not_found")
    result = refresh_journey(db, journey, user=user, commit=True)
    return {
        "journey": journey_detail(db, journey),
        "notifications_created": len(result.notifications),
    }


def _owned_journey(db: DbSession, user: CurrentUser, journey_id: UUID) -> Journey:
    journey = get_journey(db, journey_id)
    if journey.user_id != user.id:
        from app.core.errors import NotFoundError

        raise NotFoundError("Journey not found.", code="journey_not_found")
    return journey


@router.post("/{journey_id}/monitoring/activate", response_model=JourneyDetailOut)
def activate(db: DbSession, user: CurrentUser, journey_id: UUID) -> dict:
    journey = activate_monitoring(db, _owned_journey(db, user, journey_id))
    return journey_detail(db, journey)


@router.post("/{journey_id}/monitoring/pause", response_model=JourneyDetailOut)
def pause(db: DbSession, user: CurrentUser, journey_id: UUID) -> dict:
    journey = pause_monitoring(db, _owned_journey(db, user, journey_id))
    return journey_detail(db, journey)


@router.post("/{journey_id}/monitoring/resume", response_model=JourneyDetailOut)
def resume(db: DbSession, user: CurrentUser, journey_id: UUID) -> dict:
    journey = resume_monitoring(db, _owned_journey(db, user, journey_id))
    return journey_detail(db, journey)


@router.post("/{journey_id}/monitoring/stop", response_model=JourneyDetailOut)
def stop(db: DbSession, user: CurrentUser, journey_id: UUID) -> dict:
    journey = stop_monitoring(db, _owned_journey(db, user, journey_id))
    return journey_detail(db, journey)


@router.put("/{journey_id}/transfer-profile", response_model=JourneyCreateOut)
def assign_transfer_profile(
    db: DbSession,
    user: CurrentUser,
    journey_id: UUID,
    payload: JourneyProfileAssign,
) -> dict:
    journey = _owned_journey(db, user, journey_id)
    if payload.profile_id is None:
        journey.transfer_profile_id = None
    else:
        profile = db.get(TransferProfile, payload.profile_id)
        if profile is None or profile.user_id != user.id:
            from app.core.errors import NotFoundError

            raise NotFoundError(
                "Transfer profile not found.", code="transfer_profile_not_found"
            )
        journey.transfer_profile_id = profile.id
    db.commit()
    db.refresh(journey)
    notifications = 0
    if len(journey.legs) > 1:
        result = refresh_journey(db, journey, user=user, notify=True, commit=True)
        notifications = len(result.notifications)
    return {"journey": journey_detail(db, journey), "notifications_created": notifications}


@router.get("/{journey_id}/transfer-profile")
def get_transfer_profile(
    db: DbSession, user: CurrentUser, journey_id: UUID
) -> dict:
    journey = _owned_journey(db, user, journey_id)
    profile, origin = resolve_journey_profile(db, journey, user)
    from app.services.personalisation import profile_brief

    return {
        "journey_id": str(journey.id),
        "profile": profile_brief(profile, origin),
        "origin": origin,
    }


# ---------------------------------------------------------------------------
# Risk and alternatives live on /journeys/{id}/... and are implemented in
# app.api.v1.connections to keep the connection domain together.
# ---------------------------------------------------------------------------
