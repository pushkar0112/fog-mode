from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Query
from sqlalchemy import func, select

from app.api.deps import CurrentUser, DbSession
from app.core.errors import NotFoundError
from app.models import Notification
from app.schemas.notification import MarkReadOut, NotificationListOut, NotificationOut

router = APIRouter(prefix="/notifications", tags=["notifications"])


@router.get("", response_model=NotificationListOut)
def list_notifications(
    db: DbSession,
    user: CurrentUser,
    unread_only: bool = Query(default=False),
    notification_type: str | None = Query(default=None, alias="type"),
    limit: int = Query(default=50, ge=1, le=200),
) -> dict:
    query = select(Notification).where(Notification.user_id == user.id)
    if unread_only:
        query = query.where(Notification.read_at.is_(None))
    if notification_type:
        query = query.where(Notification.type == notification_type)
    notifications = db.scalars(query.order_by(Notification.created_at.desc()).limit(limit)).all()
    unread = (
        db.scalar(
            select(func.count(Notification.id)).where(
                Notification.user_id == user.id, Notification.read_at.is_(None)
            )
        )
        or 0
    )
    return {
        "items": [NotificationOut.model_validate(item) for item in notifications],
        "total": len(notifications),
        "unread": unread,
    }


@router.patch("/read-all", response_model=NotificationListOut)
def mark_all_read(db: DbSession, user: CurrentUser) -> dict:
    now = datetime.now(UTC)
    notifications = db.scalars(
        select(Notification).where(Notification.user_id == user.id, Notification.read_at.is_(None))
    ).all()
    for notification in notifications:
        notification.read_at = now
    db.commit()
    all_notifications = db.scalars(
        select(Notification)
        .where(Notification.user_id == user.id)
        .order_by(Notification.created_at.desc())
        .limit(50)
    ).all()
    return {
        "items": [NotificationOut.model_validate(item) for item in all_notifications],
        "total": len(all_notifications),
        "unread": 0,
    }


@router.patch("/{notification_id}/read", response_model=MarkReadOut)
def mark_read(db: DbSession, user: CurrentUser, notification_id: UUID) -> dict:
    notification = db.scalar(
        select(Notification).where(
            Notification.id == notification_id, Notification.user_id == user.id
        )
    )
    if notification is None:
        raise NotFoundError("Notification not found.", code="notification_not_found")
    already_read = notification.read_at is not None
    if notification.read_at is None:
        notification.read_at = datetime.now(UTC)
        db.commit()
        db.refresh(notification)
    return {
        "id": notification.id,
        "read_at": notification.read_at,
        "already_read": already_read,
    }
