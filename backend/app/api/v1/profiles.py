"""Personalised transfer profiles: CRUD and journey recalculation helpers."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Response, status
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.api.deps import CurrentUser, DbSession
from app.core.errors import NotFoundError
from app.models import Journey, TransferProfile, User
from app.schemas.personalisation import (
    TransferProfileCreate,
    TransferProfileListOut,
    TransferProfileOut,
    TransferProfileUpdate,
)
from app.services.monitor import refresh_journey

router = APIRouter(prefix="/transfer-profiles", tags=["personalisation"])


def _owned_profile(db: Session, user: User, profile_id: UUID) -> TransferProfile:
    profile = db.get(TransferProfile, profile_id)
    if profile is None or profile.user_id != user.id:
        raise NotFoundError("Transfer profile not found.", code="transfer_profile_not_found")
    return profile


def _demote_other_defaults(db: Session, user: User, keep_id: UUID | None = None) -> None:
    statement = (
        update(TransferProfile)
        .where(TransferProfile.user_id == user.id, TransferProfile.is_default.is_(True))
        .values(is_default=False)
    )
    if keep_id is not None:
        statement = statement.where(TransferProfile.id != keep_id)
    db.execute(statement)


def refresh_profile_journeys(db: Session, user: User, profile_id: UUID | None = None) -> int:
    """Recalculate journeys whose effective profile may have changed."""
    query = (
        select(Journey)
        .where(Journey.user_id == user.id)
        .order_by(Journey.travel_date.asc())
    )
    refreshed = 0
    for journey in db.scalars(query).all():
        if len(journey.legs) < 2:
            continue
        if profile_id is not None and journey.transfer_profile_id not in {None, profile_id}:
            continue
        refresh_journey(db, journey, user=user, notify=False, commit=True)
        refreshed += 1
    return refreshed


@router.get("", response_model=TransferProfileListOut)
def list_profiles(db: DbSession, user: CurrentUser) -> dict:
    profiles = list(
        db.scalars(
            select(TransferProfile)
            .where(TransferProfile.user_id == user.id)
            .order_by(TransferProfile.is_default.desc(), TransferProfile.created_at.asc())
        ).all()
    )
    return {
        "items": [TransferProfileOut.model_validate(item).model_dump() for item in profiles],
        "total": len(profiles),
    }


@router.post("", response_model=TransferProfileOut, status_code=status.HTTP_201_CREATED)
def create_profile(db: DbSession, user: CurrentUser, payload: TransferProfileCreate) -> dict:
    if payload.is_default:
        _demote_other_defaults(db, user)
    profile = TransferProfile(user_id=user.id, **payload.model_dump())
    db.add(profile)
    db.commit()
    db.refresh(profile)
    refresh_profile_journeys(db, user, profile.id)
    return TransferProfileOut.model_validate(profile).model_dump()


@router.put("/{profile_id}", response_model=TransferProfileOut)
def update_profile(
    db: DbSession, user: CurrentUser, profile_id: UUID, payload: TransferProfileUpdate
) -> dict:
    profile = _owned_profile(db, user, profile_id)
    updates = payload.model_dump(exclude_unset=True)
    if updates.get("is_default") is True:
        _demote_other_defaults(db, user, keep_id=profile.id)
    for field, value in updates.items():
        setattr(profile, field, value)
    db.commit()
    db.refresh(profile)
    refresh_profile_journeys(db, user, profile.id)
    return TransferProfileOut.model_validate(profile).model_dump()


@router.post("/{profile_id}/default", response_model=TransferProfileOut)
def make_default(db: DbSession, user: CurrentUser, profile_id: UUID) -> dict:
    profile = _owned_profile(db, user, profile_id)
    _demote_other_defaults(db, user, keep_id=profile.id)
    profile.is_default = True
    db.commit()
    db.refresh(profile)
    refresh_profile_journeys(db, user)
    return TransferProfileOut.model_validate(profile).model_dump()


@router.delete("/{profile_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_profile(db: DbSession, user: CurrentUser, profile_id: UUID) -> Response:
    profile = _owned_profile(db, user, profile_id)
    journeys = db.scalars(
        select(Journey).where(
            Journey.user_id == user.id, Journey.transfer_profile_id == profile.id
        )
    ).all()
    for journey in journeys:
        journey.transfer_profile_id = None
    db.flush()
    db.delete(profile)
    db.commit()
    refresh_profile_journeys(db, user)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
