"""Notification engine tests: generation, deduplication, channel isolation."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import delete, select

from app.core.constants import NotificationSeverity, NotificationType
from app.models import Journey, Notification, User
from app.services.monitor import latest_analyses
from app.services.notifications.service import NotificationService


def _demo_user(db) -> User:
    return db.scalar(select(User))


def test_duplicate_dedupe_key_is_not_created_twice(db):
    user = _demo_user(db)
    key = "test:dedupe:unique-key"
    db.execute(delete(Notification).where(Notification.dedupe_key == key))
    db.commit()
    service = NotificationService(db)
    first = service.create(
        user=user,
        journey=None,
        notification_type=NotificationType.JOURNEY,
        severity=NotificationSeverity.INFO,
        title="Test notification",
        message="Only once.",
        dedupe_key=key,
    )
    second = service.create(
        user=user,
        journey=None,
        notification_type=NotificationType.JOURNEY,
        severity=NotificationSeverity.INFO,
        title="Test notification",
        message="Only once.",
        dedupe_key=key,
    )
    assert first is not None
    assert second is None
    count = len(db.scalars(select(Notification).where(Notification.dedupe_key == key)).all())
    assert count == 1
    db.execute(delete(Notification).where(Notification.dedupe_key == key))
    db.commit()


def test_risk_transition_notification_is_deduplicated(db):
    user = _demo_user(db)
    journey = db.scalar(
        select(Journey).where(Journey.user_id == user.id, Journey.name.ilike("%Scenario C%"))
    )
    analysis = latest_analyses(db, journey.id)[0]
    dedupe_key = (
        f"risk:{journey.id}:{analysis.from_leg_id}:{analysis.to_leg_id}:"
        f"{analysis.risk_level}:{analysis.id}"
    )
    db.execute(delete(Notification).where(Notification.dedupe_key == dedupe_key))
    db.commit()

    service = NotificationService(db)
    created = service.notify_risk_changes(user, journey, {}, [analysis], {})
    assert len(created) == 1
    again = service.notify_risk_changes(user, journey, {}, [analysis], {})
    assert again == []
    db.execute(delete(Notification).where(Notification.dedupe_key == dedupe_key))
    db.commit()


def test_delay_notification_only_fires_on_increase(db):
    user = _demo_user(db)
    journey = db.scalar(
        select(Journey).where(Journey.user_id == user.id, Journey.name.ilike("%Scenario C%"))
    )
    leg = sorted(journey.legs, key=lambda item: item.sequence)[0]
    captured_at = datetime.now(UTC)
    dedupe_key = (
        f"delay:{journey.id}:{leg.train.number}:{leg.service_date.isoformat()}:88:delayed:"
        f"{captured_at.isoformat()}"
    )
    db.execute(delete(Notification).where(Notification.dedupe_key == dedupe_key))
    db.commit()
    service = NotificationService(db)
    first = service.notify_delay_increase(
        user,
        journey,
        leg,
        old_delay=50,
        new_delay=88,
        status="delayed",
        captured_at=captured_at,
    )
    no_increase = service.notify_delay_increase(
        user,
        journey,
        leg,
        old_delay=88,
        new_delay=88,
        status="delayed",
        captured_at=captured_at,
    )
    assert first is not None
    assert no_increase is None
    db.execute(delete(Notification).where(Notification.dedupe_key == dedupe_key))
    db.commit()


def test_delivery_channels_are_mocked_and_in_app(db):
    user = _demo_user(db)
    notification = Notification(
        user_id=user.id,
        type="journey",
        severity="info",
        title="Channel test",
        message="Channel test",
        dedupe_key="test:channel",
    )
    results = NotificationService(db).deliver(notification, user)
    channels = {result["channel"] for result in results}
    assert "in_app" in channels
    assert channels <= {"in_app", "email", "sms"}
    for result in results:
        if result["channel"] != "in_app":
            assert result["status"] == "mocked"
