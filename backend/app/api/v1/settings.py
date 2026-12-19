from __future__ import annotations

from fastapi import APIRouter

from app.api.deps import CurrentUser, DbSession
from app.schemas.dashboard import UserSettingsOut, UserSettingsUpdate

router = APIRouter(prefix="/settings", tags=["settings"])


@router.get("", response_model=UserSettingsOut)
def get_settings(user: CurrentUser) -> dict:
    return UserSettingsOut.model_validate(user).model_dump()


@router.put("", response_model=UserSettingsOut)
def update_settings(db: DbSession, user: CurrentUser, payload: UserSettingsUpdate) -> dict:
    updates = payload.model_dump(exclude_unset=True)
    for field, value in updates.items():
        setattr(user, field, value)
    if not user.quiet_hours_start:
        user.quiet_hours_start = None
    if not user.quiet_hours_end:
        user.quiet_hours_end = None
    db.commit()
    db.refresh(user)
    return UserSettingsOut.model_validate(user).model_dump()
