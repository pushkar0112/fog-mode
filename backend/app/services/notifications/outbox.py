"""Durable PostgreSQL outbox for Amazon SNS notification delivery.

The backend creates outbox rows in the same transaction as notifications.
Lambda is the only SNS publisher. It claims pending rows with a lease and
acknowledges delivery with a claim token. Delivery is safe at-least-once, not
exactly-once.
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import and_, or_, select, update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.constants import NotificationType
from app.models import AdminAuditLog, Notification, NotificationDeliveryOutbox, utcnow

logger = logging.getLogger(__name__)


def notification_event_payload(notification: Notification) -> dict[str, Any]:
    """Return a safe, PII-free alert payload for SNS and Lambda results."""
    payload = notification.payload or {}
    created_at = notification.created_at or datetime.now(UTC)
    risk_level = payload.get("risk_level")
    if risk_level is None and notification.type == NotificationType.RISK_CHANGE.value:
        risk_level = payload.get("previous_risk")
    return {
        "id": str(notification.id),
        "type": notification.type,
        "severity": notification.severity,
        "title": notification.title,
        "message": notification.message,
        "journey_reference": str(notification.journey_id) if notification.journey_id else None,
        "analysis_id": str(notification.analysis_id) if notification.analysis_id else None,
        "risk_level": risk_level,
        "reason": payload.get("reason") or notification.message,
        "timestamp": created_at.isoformat(),
        "simulated": bool(payload.get("simulated", False)),
    }


def enqueue_sns_notification(
    db: Session, notification: Notification
) -> NotificationDeliveryOutbox | None:
    """Create a pending outbox row atomically in the notification transaction."""
    if not settings.sns_outbox_enabled:
        return None
    row = NotificationDeliveryOutbox(
        notification_id=notification.id,
        channel="sns",
        status="pending",
        attempt_count=0,
        created_at=utcnow(),
        updated_at=utcnow(),
    )
    db.add(row)
    db.flush()
    return row


def claim_pending_deliveries(
    db: Session,
    *,
    event_id: str,
    now: datetime | None = None,
    limit: int | None = None,
) -> list[dict[str, Any]]:
    """Claim retryable outbox rows under row locks and return a delivery batch."""
    if not settings.sns_outbox_enabled:
        return []
    now = (now or datetime.now(UTC)).astimezone(UTC)
    max_attempts = max(1, int(settings.sns_outbox_max_attempts))
    lease_seconds = max(10, int(settings.sns_outbox_claim_lease_seconds))
    batch_limit = max(1, int(limit or settings.sns_outbox_batch_limit))

    query = (
        select(NotificationDeliveryOutbox)
        .where(
            NotificationDeliveryOutbox.attempt_count < max_attempts,
            or_(
                NotificationDeliveryOutbox.status.in_(["pending", "failed"]),
                and_(
                    NotificationDeliveryOutbox.status == "processing",
                    or_(
                        NotificationDeliveryOutbox.claim_expires_at.is_(None),
                        NotificationDeliveryOutbox.claim_expires_at <= now,
                    ),
                ),
            ),
        )
        .order_by(
            NotificationDeliveryOutbox.created_at.asc(),
            NotificationDeliveryOutbox.id.asc(),
        )
        .limit(batch_limit)
        .with_for_update(skip_locked=True)
    )
    rows = list(db.scalars(query).all())
    if not rows:
        db.commit()
        return []

    claim_token = uuid.uuid4().hex
    batch: list[dict[str, Any]] = []
    for row in rows:
        row.status = "processing"
        row.claim_token = claim_token
        row.claim_expires_at = now + timedelta(seconds=lease_seconds)
        row.attempt_count += 1
        row.last_attempt_at = now
        row.updated_at = now
        notification = db.get(Notification, row.notification_id)
        if notification is None:
            row.status = "failed"
            row.claim_token = None
            row.claim_expires_at = None
            row.last_error = "notification_missing"
            continue
        batch.append(
            {
                "outbox_id": str(row.id),
                "notification_id": str(row.notification_id),
                "claim_token": claim_token,
                "attempt": row.attempt_count,
                "event_id": event_id,
                "recipient_id": str(notification.user_id),
                "notification": notification_event_payload(notification),
            }
        )
    db.commit()
    return batch


def acknowledge_delivery_results(
    db: Session,
    results: list[dict[str, Any]],
    *,
    now: datetime | None = None,
) -> dict[str, int]:
    """Apply delivery acknowledgements only for the current claim token."""
    now = (now or datetime.now(UTC)).astimezone(UTC)
    delivered = 0
    failed = 0
    ignored = 0

    for item in results:
        if not isinstance(item, dict):
            ignored += 1
            continue
        try:
            outbox_id = uuid.UUID(str(item.get("outbox_id")))
        except (TypeError, ValueError):
            ignored += 1
            continue
        claim_token = str(item.get("claim_token") or "").strip()
        if not claim_token:
            ignored += 1
            continue
        status = str(item.get("status") or "").strip().lower()
        if status == "delivered":
            message_id = str(item.get("sns_message_id") or "").strip()[:255] or None
            statement = (
                update(NotificationDeliveryOutbox)
                .where(
                    NotificationDeliveryOutbox.id == outbox_id,
                    NotificationDeliveryOutbox.status == "processing",
                    NotificationDeliveryOutbox.claim_token == claim_token,
                )
                .values(
                    status="delivered",
                    delivered_at=now,
                    claim_token=None,
                    claim_expires_at=None,
                    last_error=None,
                    sns_message_id=message_id,
                    updated_at=now,
                )
            )
            if db.execute(statement).rowcount == 1:
                delivered += 1
            else:
                ignored += 1
        elif status == "failed":
            error = str(item.get("error") or "sns_delivery_failed").strip()[:500]
            statement = (
                update(NotificationDeliveryOutbox)
                .where(
                    NotificationDeliveryOutbox.id == outbox_id,
                    NotificationDeliveryOutbox.status == "processing",
                    NotificationDeliveryOutbox.claim_token == claim_token,
                )
                .values(
                    status="failed",
                    claim_token=None,
                    claim_expires_at=None,
                    last_error=error,
                    updated_at=now,
                )
            )
            if db.execute(statement).rowcount == 1:
                failed += 1
            else:
                ignored += 1
        else:
            ignored += 1

    db.commit()
    return {"delivered": delivered, "failed": failed, "ignored": ignored}


_OUTBOX_STATUSES = {"pending", "processing", "delivered", "failed"}


def list_outbox_rows(
    db: Session,
    *,
    status: str | None = None,
    limit: int = 25,
) -> list[dict[str, Any]]:
    """Return safe outbox diagnostics for admin operators."""
    bounded_limit = max(1, min(int(limit), 100))
    query = select(NotificationDeliveryOutbox)
    if status is not None:
        normalized = status.strip().lower()
        if normalized not in _OUTBOX_STATUSES:
            raise ValueError("invalid outbox status")
        query = query.where(NotificationDeliveryOutbox.status == normalized)
    rows = db.scalars(
        query.order_by(
            NotificationDeliveryOutbox.created_at.desc(),
            NotificationDeliveryOutbox.id.desc(),
        ).limit(bounded_limit)
    ).all()
    max_attempts = max(1, int(settings.sns_outbox_max_attempts))
    return [
        {
            "outbox_id": str(row.id),
            "notification_id": str(row.notification_id),
            "channel": row.channel,
            "status": row.status,
            "attempt_count": row.attempt_count,
            "max_attempts": max_attempts,
            "exhausted": row.status == "failed" and row.attempt_count >= max_attempts,
            "last_attempt_at": row.last_attempt_at.isoformat() if row.last_attempt_at else None,
            "last_error": row.last_error,
            "delivered_at": row.delivered_at.isoformat() if row.delivered_at else None,
            "sns_message_id": row.sns_message_id,
            "created_at": row.created_at.isoformat() if row.created_at else None,
            "updated_at": row.updated_at.isoformat() if row.updated_at else None,
        }
        for row in rows
    ]


def requeue_failed_deliveries(
    db: Session,
    *,
    outbox_ids: list[uuid.UUID],
    actor_user_id: uuid.UUID | None,
    actor_email: str,
    reason: str,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Requeue explicitly selected failed rows and write admin audit records.

    Delivered rows are never changed. Pending and in-flight rows are skipped
    because they are already claimable or owned by another invocation.
    """
    now = (now or datetime.now(UTC)).astimezone(UTC)
    unique_ids = list(dict.fromkeys(outbox_ids))
    rows = list(
        db.scalars(
            select(NotificationDeliveryOutbox)
            .where(NotificationDeliveryOutbox.id.in_(unique_ids))
            .with_for_update()
        ).all()
    )
    rows_by_id = {row.id: row for row in rows}
    requeued: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []

    for outbox_id in unique_ids:
        row = rows_by_id.get(outbox_id)
        if row is None:
            skipped.append({"outbox_id": str(outbox_id), "reason": "not_found"})
            continue
        if row.status == "delivered":
            skipped.append({"outbox_id": str(outbox_id), "reason": "already_delivered"})
            continue
        if row.status != "failed":
            skipped.append(
                {
                    "outbox_id": str(outbox_id),
                    "reason": f"not_failed_status_{row.status}",
                }
            )
            continue

        previous_attempt_count = row.attempt_count
        previous_last_error = row.last_error
        previous_last_attempt_at = row.last_attempt_at
        notification_id = row.notification_id
        row.status = "pending"
        row.attempt_count = 0
        row.claim_token = None
        row.claim_expires_at = None
        row.last_attempt_at = None
        row.last_error = None
        row.updated_at = now

        db.add(
            AdminAuditLog(
                actor_user_id=actor_user_id,
                actor_email=actor_email,
                action="notification_outbox.requeue",
                resource_type="notification_delivery_outbox",
                resource_id=str(row.id),
                reason=reason,
                details={
                    "notification_id": str(notification_id),
                    "previous_status": "failed",
                    "previous_attempt_count": previous_attempt_count,
                    "previous_last_error": previous_last_error,
                    "previous_last_attempt_at": (
                        previous_last_attempt_at.isoformat()
                        if previous_last_attempt_at
                        else None
                    ),
                    "new_status": "pending",
                    "new_attempt_count": 0,
                },
                created_at=now,
            )
        )
        requeued.append(
            {
                "outbox_id": str(row.id),
                "notification_id": str(notification_id),
                "previous_attempt_count": previous_attempt_count,
            }
        )

    if not requeued:
        db.add(
            AdminAuditLog(
                actor_user_id=actor_user_id,
                actor_email=actor_email,
                action="notification_outbox.requeue",
                resource_type="notification_delivery_outbox",
                resource_id=None,
                reason=reason,
                details={
                    "requested_outbox_ids": [str(outbox_id) for outbox_id in unique_ids],
                    "requeued": [],
                    "skipped": skipped,
                },
                created_at=now,
            )
        )

    db.commit()
    logger.info(
        "notification_outbox_requeue_requested",
        extra={
            "requested": len(unique_ids),
            "requeued": len(requeued),
            "skipped": len(skipped),
            "actor_user_id": str(actor_user_id) if actor_user_id else None,
        },
    )
    return {
        "requeued_count": len(requeued),
        "skipped_count": len(skipped),
        "requeued": requeued,
        "skipped": skipped,
    }
