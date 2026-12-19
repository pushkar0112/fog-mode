"""Admin-only SNS outbox inspection and requeue tests."""

from __future__ import annotations

import time
import uuid
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select

from app.core.config import settings
from app.core.constants import NotificationSeverity, NotificationType, UserRole
from app.main import app
from app.models import (
    AdminAuditLog,
    Notification,
    NotificationDeliveryOutbox,
    User,
)
from app.services.notifications.outbox import (
    claim_pending_deliveries,
    requeue_failed_deliveries,
)
from app.services.notifications.service import NotificationService


def _register(client: TestClient, email: str, name: str):
    return client.post(
        "/api/v1/auth/register",
        json={"email": email, "full_name": name, "password": "StrongPass123!"},
    )


def _make_admin(db, client: TestClient, email: str, name: str) -> tuple[User, str]:
    response = _register(client, email, name)
    assert response.status_code == 201, response.text
    user = db.get(User, response.json()["user"]["id"])
    assert user is not None
    user.role = UserRole.ADMIN.value
    db.commit()
    login = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "StrongPass123!"},
    )
    assert login.status_code == 200
    return user, client.cookies.get("fogmode_csrf_token") or ""


def _create_outbox_row(
    db, *, key: str, status: str = "failed"
) -> tuple[Notification, NotificationDeliveryOutbox]:
    user = db.scalar(select(User).where(User.is_demo.is_(True))) or db.scalar(select(User))
    assert user is not None
    notification = NotificationService(db).create(
        user=user,
        journey=None,
        notification_type=NotificationType.RISK_CHANGE,
        severity=NotificationSeverity.WARNING,
        title="Outbox admin test alert",
        message="Transfer risk changed; simulated test alert.",
        dedupe_key=f"outbox-admin:{key}:{time.time_ns()}",
        payload={
            "risk_level": "caution",
            "previous_risk": "safe",
            "reason": "Outbox admin test reason.",
            "simulated": True,
        },
    )
    assert notification is not None
    row = db.scalar(
        select(NotificationDeliveryOutbox).where(
            NotificationDeliveryOutbox.notification_id == notification.id
        )
    )
    assert row is not None
    now = datetime.now(UTC)
    row.status = status
    row.claim_token = None
    row.claim_expires_at = None
    row.delivered_at = None
    row.sns_message_id = None
    row.last_error = None
    row.last_attempt_at = None
    if status == "failed":
        row.attempt_count = settings.sns_outbox_max_attempts
        row.last_error = "RuntimeError: sns unavailable"
        row.last_attempt_at = now - timedelta(minutes=5)
    elif status == "delivered":
        row.attempt_count = 1
        row.delivered_at = now - timedelta(minutes=10)
        row.sns_message_id = "msg-existing-1"
        row.last_attempt_at = now - timedelta(minutes=10)
    elif status == "processing":
        row.attempt_count = 1
        row.claim_token = "active-token"
        row.claim_expires_at = now + timedelta(minutes=5)
        row.last_attempt_at = now - timedelta(seconds=10)
    elif status == "pending":
        row.attempt_count = 0
    db.commit()
    db.refresh(row)
    return notification, row


def _cleanup(
    db,
    *,
    notifications: list[Notification],
    rows: list[NotificationDeliveryOutbox],
    users: list[User],
) -> None:
    resource_ids = [str(row.id) for row in rows]
    if resource_ids:
        db.execute(
            delete(AdminAuditLog).where(
                AdminAuditLog.resource_id.in_(resource_ids)
            )
        )
    if users:
        db.execute(
            delete(AdminAuditLog).where(
                AdminAuditLog.actor_user_id.in_([user.id for user in users])
            )
        )
    if notifications:
        db.execute(
            delete(Notification).where(
                Notification.id.in_([notification.id for notification in notifications])
            )
        )
    if users:
        db.execute(delete(User).where(User.id.in_([user.id for user in users])))
    db.commit()


def test_admin_outbox_requeue_is_rbac_csrf_protected_and_audited(db, monkeypatch):
    monkeypatch.setattr(settings, "sns_outbox_enabled", True)
    notifications: list[Notification] = []
    rows: list[NotificationDeliveryOutbox] = []
    users: list[User] = []
    with TestClient(app) as admin_client, TestClient(app) as passenger_client:
        admin, csrf_admin = _make_admin(
            db, admin_client, f"outbox.admin.{time.time_ns()}@example.com", "Outbox Admin"
        )
        passenger_res = _register(
            passenger_client,
            f"outbox.passenger.{time.time_ns()}@example.com",
            "Outbox Passenger",
        )
        assert passenger_res.status_code == 201
        passenger = db.get(User, passenger_res.json()["user"]["id"])
        assert passenger is not None
        csrf_passenger = passenger_client.cookies.get("fogmode_csrf_token") or ""
        users.extend([admin, passenger])

        notification, row = _create_outbox_row(db, key="rbac")
        notifications.append(notification)
        rows.append(row)
        payload = {"outbox_ids": [str(row.id)], "reason": "Retry after SNS configuration fix"}

        try:
            assert passenger_client.get("/api/v1/admin/notifications/outbox").status_code == 403
            forbidden_requeue = passenger_client.post(
                "/api/v1/admin/notifications/outbox/requeue",
                json=payload,
                headers={"X-CSRF-Token": csrf_passenger},
            )
            assert forbidden_requeue.status_code == 403

            missing_csrf = admin_client.post(
                "/api/v1/admin/notifications/outbox/requeue", json=payload
            )
            assert missing_csrf.status_code == 403
            assert missing_csrf.json()["error"]["code"] == "csrf_validation_failed"
            db.refresh(row)
            assert row.status == "failed"

            listed = admin_client.get(
                "/api/v1/admin/notifications/outbox?status=failed&limit=100"
            )
            assert listed.status_code == 200
            listed_ids = {item["outbox_id"] for item in listed.json()["items"]}
            assert str(row.id) in listed_ids
            failed_item = next(
                item for item in listed.json()["items"] if item["outbox_id"] == str(row.id)
            )
            assert failed_item["attempt_count"] == settings.sns_outbox_max_attempts
            assert failed_item["exhausted"] is True
            assert failed_item["last_error"] == "RuntimeError: sns unavailable"

            requeued = admin_client.post(
                "/api/v1/admin/notifications/outbox/requeue",
                json=payload,
                headers={"X-CSRF-Token": csrf_admin},
            )
            assert requeued.status_code == 200, requeued.text
            body = requeued.json()
            assert body["requeued_count"] == 1
            assert body["skipped_count"] == 0
            assert body["requeued"][0]["outbox_id"] == str(row.id)
            assert body["requeued"][0]["previous_attempt_count"] == settings.sns_outbox_max_attempts

            db.expire_all()
            db.refresh(row)
            assert row.status == "pending"
            assert row.attempt_count == 0
            assert row.last_error is None
            assert row.claim_token is None
            assert row.claim_expires_at is None
            assert row.delivered_at is None
            assert row.notification_id == notification.id

            audits = db.scalars(
                select(AdminAuditLog).where(AdminAuditLog.resource_id == str(row.id))
            ).all()
            assert len(audits) == 1
            audit = audits[0]
            assert audit.action == "notification_outbox.requeue"
            assert audit.actor_user_id == admin.id
            assert audit.actor_email == admin.email
            assert audit.reason == "Retry after SNS configuration fix"
            assert audit.resource_type == "notification_delivery_outbox"
            assert audit.details["notification_id"] == str(notification.id)
            assert audit.details["previous_status"] == "failed"
            assert audit.details["previous_attempt_count"] == settings.sns_outbox_max_attempts
            assert audit.details["previous_last_error"] == "RuntimeError: sns unavailable"
            assert audit.details["new_status"] == "pending"
        finally:
            db.rollback()
            _cleanup(db, notifications=notifications, rows=rows, users=users)


def test_admin_requeue_skips_delivered_processing_pending_and_missing(db, monkeypatch):
    monkeypatch.setattr(settings, "sns_outbox_enabled", True)
    notifications: list[Notification] = []
    rows: list[NotificationDeliveryOutbox] = []
    users: list[User] = []
    with TestClient(app) as admin_client:
        admin, csrf_admin = _make_admin(
            db, admin_client, f"outbox.admin2.{time.time_ns()}@example.com", "Outbox Admin 2"
        )
        users.append(admin)
        failed_notification, failed_row = _create_outbox_row(db, key="failed")
        delivered_notification, delivered_row = _create_outbox_row(
            db, key="delivered", status="delivered"
        )
        processing_notification, processing_row = _create_outbox_row(
            db, key="processing", status="processing"
        )
        pending_notification, pending_row = _create_outbox_row(
            db, key="pending", status="pending"
        )
        notifications.extend(
            [
                failed_notification,
                delivered_notification,
                processing_notification,
                pending_notification,
            ]
        )
        rows.extend([failed_row, delivered_row, processing_row, pending_row])
        missing_id = uuid.uuid4()
        delivered_snapshot = (
            delivered_row.status,
            delivered_row.attempt_count,
            delivered_row.delivered_at,
            delivered_row.sns_message_id,
        )
        processing_snapshot = (
            processing_row.status,
            processing_row.claim_token,
            processing_row.claim_expires_at,
            processing_row.attempt_count,
        )

        try:
            response = admin_client.post(
                "/api/v1/admin/notifications/outbox/requeue",
                json={
                    "outbox_ids": [
                        str(failed_row.id),
                        str(delivered_row.id),
                        str(processing_row.id),
                        str(pending_row.id),
                        str(missing_id),
                    ],
                    "reason": "Operator requeue after DLQ inspection",
                },
                headers={"X-CSRF-Token": csrf_admin},
            )
            assert response.status_code == 200, response.text
            body = response.json()
            assert body["requeued_count"] == 1
            assert body["skipped_count"] == 4
            reasons = {item["outbox_id"]: item["reason"] for item in body["skipped"]}
            assert reasons[str(delivered_row.id)] == "already_delivered"
            assert reasons[str(processing_row.id)] == "not_failed_status_processing"
            assert reasons[str(pending_row.id)] == "not_failed_status_pending"
            assert reasons[str(missing_id)] == "not_found"

            db.expire_all()
            for row in rows:
                db.refresh(row)
            assert failed_row.status == "pending"
            assert failed_row.attempt_count == 0
            assert delivered_row.status == "delivered"
            assert (
                delivered_row.status,
                delivered_row.attempt_count,
                delivered_row.delivered_at,
                delivered_row.sns_message_id,
            ) == delivered_snapshot
            assert processing_row.status == "processing"
            assert (
                processing_row.status,
                processing_row.claim_token,
                processing_row.claim_expires_at,
                processing_row.attempt_count,
            ) == processing_snapshot
            assert pending_row.status == "pending"
            assert pending_row.attempt_count == 0

            audit_count = db.scalar(
                select(func.count(AdminAuditLog.id)).where(
                    AdminAuditLog.resource_id.in_(
                        [str(row.id) for row in rows]
                    )
                )
            )
            assert audit_count == 1

            # A second requeue of the now-pending row is skipped; delivered is never touched.
            repeat = admin_client.post(
                "/api/v1/admin/notifications/outbox/requeue",
                json={
                    "outbox_ids": [str(failed_row.id), str(delivered_row.id)],
                    "reason": "Repeat request must be safe",
                },
                headers={"X-CSRF-Token": csrf_admin},
            )
            assert repeat.status_code == 200
            repeat_body = repeat.json()
            assert repeat_body["requeued_count"] == 0
            assert {item["reason"] for item in repeat_body["skipped"]} == {
                "not_failed_status_pending",
                "already_delivered",
            }
            db.expire_all()
            db.refresh(failed_row)
            db.refresh(delivered_row)
            assert failed_row.status == "pending"
            assert delivered_row.status == "delivered"
            repeat_audit = db.scalar(
                select(AdminAuditLog).where(
                    AdminAuditLog.action == "notification_outbox.requeue",
                    AdminAuditLog.resource_id.is_(None),
                    AdminAuditLog.reason == "Repeat request must be safe",
                )
            )
            assert repeat_audit is not None
            assert repeat_audit.details["requeued"] == []
            assert len(repeat_audit.details["skipped"]) == 2

            # The requeued failed row is claimable again with a fresh attempt count.
            batch = claim_pending_deliveries(db, event_id="evt-admin-requeue-claim")
            claimed = next(
                item for item in batch if item["outbox_id"] == str(failed_row.id)
            )
            assert claimed["attempt"] == 1
            assert claimed["notification_id"] == str(failed_notification.id)
        finally:
            db.rollback()
            _cleanup(db, notifications=notifications, rows=rows, users=users)


def test_admin_requeue_disabled_validation_and_direct_delivered_guard(db, monkeypatch):
    monkeypatch.setattr(settings, "sns_outbox_enabled", True)
    notifications: list[Notification] = []
    rows: list[NotificationDeliveryOutbox] = []
    users: list[User] = []
    with TestClient(app) as admin_client:
        admin, csrf_admin = _make_admin(
            db, admin_client, f"outbox.admin3.{time.time_ns()}@example.com", "Outbox Admin 3"
        )
        users.append(admin)
        notification, row = _create_outbox_row(db, key="disabled")
        notifications.append(notification)
        rows.append(row)
        monkeypatch.setattr(settings, "sns_outbox_enabled", False)
        try:
            disabled = admin_client.post(
                "/api/v1/admin/notifications/outbox/requeue",
                json={"outbox_ids": [str(row.id)], "reason": "Requeue while disabled"},
                headers={"X-CSRF-Token": csrf_admin},
            )
            assert disabled.status_code == 409
            assert disabled.json()["error"]["code"] == "sns_outbox_disabled"
            db.refresh(row)
            assert row.status == "failed"

            bad_status = admin_client.get("/api/v1/admin/notifications/outbox?status=unknown")
            assert bad_status.status_code == 422

            monkeypatch.setattr(settings, "sns_outbox_enabled", True)
            short_reason = admin_client.post(
                "/api/v1/admin/notifications/outbox/requeue",
                json={"outbox_ids": [str(row.id)], "reason": "  "},
                headers={"X-CSRF-Token": csrf_admin},
            )
            assert short_reason.status_code == 422
            empty_ids = admin_client.post(
                "/api/v1/admin/notifications/outbox/requeue",
                json={"outbox_ids": [], "reason": "Valid reason"},
                headers={"X-CSRF-Token": csrf_admin},
            )
            assert empty_ids.status_code == 422

            # Service-level guard: delivered rows are never changed by direct calls either.
            delivered_notification, delivered_row = _create_outbox_row(
                db, key="direct-delivered", status="delivered"
            )
            notifications.append(delivered_notification)
            rows.append(delivered_row)
            db.refresh(delivered_row)
            snapshot = (
                delivered_row.status,
                delivered_row.delivered_at,
                delivered_row.sns_message_id,
                delivered_row.attempt_count,
            )
            result = requeue_failed_deliveries(
                db,
                outbox_ids=[delivered_row.id],
                actor_user_id=admin.id,
                actor_email=admin.email,
                reason="Direct guard check",
            )
            assert result["requeued_count"] == 0
            assert result["skipped"][0]["reason"] == "already_delivered"
            db.expire_all()
            db.refresh(delivered_row)
            assert (
                delivered_row.status,
                delivered_row.delivered_at,
                delivered_row.sns_message_id,
                delivered_row.attempt_count,
            ) == snapshot
        finally:
            db.rollback()
            _cleanup(db, notifications=notifications, rows=rows, users=users)
