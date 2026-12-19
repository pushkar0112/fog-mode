"""Notification generation and delivery.

Generation is separate from risk calculation: the risk engine never writes
notifications. Delivery channels are pluggable adapters; local development uses
in-app storage plus logging-only mock email/SMS adapters.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.constants import (
    RISK_SEVERITY,
    DataSource,
    MonitoringState,
    NotificationSeverity,
    NotificationType,
    RiskLevel,
    format_ist_time,
)
from app.models import (
    ConnectionAnalysis,
    Journey,
    JourneyLeg,
    Notification,
    User,
)
from app.services.notifications.outbox import (
    enqueue_sns_notification,
    notification_event_payload,
)

logger = logging.getLogger(__name__)

__all__ = [
    "ChannelMessage",
    "EmailAdapter",
    "NotificationService",
    "SmsAdapter",
    "group_latest_analyses",
    "notification_counts",
    "notification_event_payload",
    "stale_dedupe_key",
]


@dataclass
class ChannelMessage:
    channel: str
    recipient: str
    subject: str
    body: str


class EmailAdapter:
    """Development-only adapter. It logs instead of sending real email."""

    def send(self, message: ChannelMessage) -> dict:
        logger.info(
            "mock_email_delivery",
            extra={"channel": "email", "recipient": message.recipient},
            # Structured payloads are intentionally not persisted as PII.
        )
        return {"channel": "email", "status": "mocked", "recipient": message.recipient}


class SmsAdapter:
    """Development-only adapter. It logs instead of sending real SMS."""

    def send(self, message: ChannelMessage) -> dict:
        logger.info(
            "mock_sms_delivery",
            extra={"channel": "sms", "recipient": message.recipient},
        )
        return {"channel": "sms", "status": "mocked", "recipient": message.recipient}


class NotificationService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.email = EmailAdapter()
        self.sms = SmsAdapter()

    # ------------------------------------------------------------------ create
    def create(
        self,
        *,
        user: User,
        journey: Journey | None,
        notification_type: NotificationType,
        severity: NotificationSeverity,
        title: str,
        message: str,
        dedupe_key: str,
        analysis: ConnectionAnalysis | None = None,
        payload: dict | None = None,
    ) -> Notification | None:
        """Create an in-app notification once per dedupe key.

        Returns ``None`` when an equivalent notification already exists, which
        prevents repeated alerts for an unchanged risk state.
        """
        existing = self.db.scalar(
            select(Notification).where(
                Notification.user_id == user.id,
                Notification.dedupe_key == dedupe_key,
            )
        )
        if existing is not None:
            return None

        notification = Notification(
            user_id=user.id,
            journey_id=journey.id if journey else None,
            analysis_id=analysis.id if analysis else None,
            type=notification_type.value,
            severity=severity.value,
            title=title,
            message=message,
            dedupe_key=dedupe_key,
            payload=payload or {},
        )
        self.db.add(notification)
        try:
            with self.db.begin_nested():
                self.db.flush()
        except IntegrityError:
            # Unique constraint is the final guard against duplicate delivery.
            logger.warning("notification_dedupe_conflict", extra={"dedupe_key": dedupe_key})
            return None
        enqueue_sns_notification(self.db, notification)
        self.deliver(notification, user)
        return notification

    # ----------------------------------------------------------------- deliver
    def deliver(self, notification: Notification, user: User) -> list[dict]:
        """Deliver to local logging channels and in-app storage only.

        Amazon SNS delivery is owned by the Lambda outbox publisher, not by the
        backend. This keeps exactly one SNS publishing path.
        """
        results: list[dict] = []
        if user.email_notifications:
            results.append(
                self.email.send(
                    ChannelMessage(
                        channel="email",
                        recipient=user.email,
                        subject=notification.title,
                        body=notification.message,
                    )
                )
            )
        if user.sms_notifications:
            results.append(
                self.sms.send(
                    ChannelMessage(
                        channel="sms",
                        recipient="demo-number-not-configured",
                        subject=notification.title,
                        body=notification.message,
                    )
                )
            )
        # In-app delivery is the persisted notification itself.
        results.append({"channel": "in_app", "status": "delivered"})
        return results

    # ------------------------------------------------------------ notifications
    def journey_started(self, user: User, journey: Journey) -> Notification | None:
        legs = list(journey.legs or [])
        simulated = (
            all(leg.train.data_source == DataSource.SIMULATED.value for leg in legs)
            if legs
            else True
        )
        return self.create(
            user=user,
            journey=journey,
            notification_type=NotificationType.JOURNEY,
            severity=NotificationSeverity.INFO,
            title="Journey monitoring started",
            message=(
                f"Fog Mode is now monitoring {journey.name} on "
                f"{journey.travel_date.strftime('%d %b %Y')}. Recheck the data source "
                "shown on each leg before travel."
            ),
            dedupe_key=f"journey-started:{journey.id}",
            payload={"simulated": simulated},
        )

    def notify_delay_increase(
        self,
        user: User,
        journey: Journey,
        leg: JourneyLeg,
        *,
        old_delay: int,
        new_delay: int,
        status: str,
        captured_at: datetime,
    ) -> Notification | None:
        if not user.delay_alerts:
            return None
        if getattr(leg, "boarding_confirmed_at", None) is not None:
            # Passenger has boarded this train; further delay alerts are obsolete.
            return None
        if new_delay <= old_delay or (new_delay - old_delay) < 1:
            return None
        increase = new_delay - old_delay
        severity = (
            NotificationSeverity.CRITICAL
            if new_delay >= 60
            else NotificationSeverity.WARNING
            if new_delay >= 20
            else NotificationSeverity.INFO
        )
        return self.create(
            user=user,
            journey=journey,
            notification_type=NotificationType.DELAY,
            severity=severity,
            title=f"{leg.train.number} delayed by {new_delay} min",
            message=(
                f"{leg.train.name} is now {new_delay} minutes late "
                f"(+{increase} min since the last update) on your journey to "
                f"{leg.to_station.name}. Check the source and freshness details before travel."
            ),
            dedupe_key=(
                f"delay:{journey.id}:{leg.train.number}:{leg.service_date.isoformat()}:"
                f"{new_delay}:{status}:{captured_at.isoformat()}"
            ),
            payload={
                "train_number": leg.train.number,
                "delay_minutes": new_delay,
                "increase_minutes": increase,
                "status": status,
                "captured_at": captured_at.isoformat(),
                "simulated": leg.train.data_source == DataSource.SIMULATED.value,
            },
        )

    def notify_risk_changes(
        self,
        user: User,
        journey: Journey,
        previous: dict[tuple, ConnectionAnalysis],
        current: list[ConnectionAnalysis],
        alternatives_by_analysis: dict,
    ) -> list[Notification]:
        created: list[Notification] = []
        for analysis in current:
            if getattr(analysis.to_leg, "boarding_confirmed_at", None) is not None:
                # Boarding for the onward train is confirmed; connection alerts are obsolete.
                continue
            key = (analysis.from_leg_id, analysis.to_leg_id)
            prev = previous.get(key)
            previous_level = prev.risk_level if prev else RiskLevel.SAFE.value
            if not user.risk_alerts:
                continue
            if analysis.risk_level == previous_level:
                continue
            prev_sev = RISK_SEVERITY.get(previous_level, 0)
            curr_sev = RISK_SEVERITY.get(analysis.risk_level, 0)
            is_recovery = (
                curr_sev < prev_sev
                and prev is not None
                and journey.monitoring_state
                in {MonitoringState.ACTIVE.value, MonitoringState.DISRUPTED.value}
            )

            interchange = analysis.from_leg.to_station
            if is_recovery:
                title = f"Connection risk improved at {interchange.code}"
                severity = NotificationSeverity.INFO
            else:
                title_map = {
                    RiskLevel.CAUTION.value: f"Connection needs attention at {interchange.code}",
                    RiskLevel.HIGH_RISK.value: f"High risk connection at {interchange.code}",
                    RiskLevel.MISSED.value: f"Connection missed at {interchange.code}",
                    RiskLevel.UNKNOWN.value: f"Connection unverified at {interchange.code}",
                }
                severity_map = {
                    RiskLevel.CAUTION.value: NotificationSeverity.WARNING,
                    RiskLevel.HIGH_RISK.value: NotificationSeverity.CRITICAL,
                    RiskLevel.MISSED.value: NotificationSeverity.CRITICAL,
                    RiskLevel.UNKNOWN.value: NotificationSeverity.WARNING,
                }
                if analysis.risk_level not in title_map:
                    continue
                title = title_map[analysis.risk_level]
                severity = severity_map[analysis.risk_level]
            buffer_text = (
                f"{analysis.connection_buffer_minutes:+.0f} min buffer"
                if analysis.connection_buffer_minutes is not None
                else "insufficient data"
            )
            notification = self.create(
                user=user,
                journey=journey,
                analysis=analysis,
                notification_type=NotificationType.RISK_CHANGE,
                severity=severity,
                title=title,
                message=(
                    f"{analysis.from_leg.train.number} → {analysis.to_leg.train.number} at "
                    f"{interchange.name}: risk changed from {previous_level.replace('_', ' ')} "
                    f"to {analysis.risk_level.replace('_', ' ')} ({buffer_text}). "
                    f"{analysis.recommended_action}"
                ),
                dedupe_key=(
                    f"risk:{journey.id}:{analysis.from_leg_id}:{analysis.to_leg_id}:"
                    f"{analysis.risk_level}:{analysis.id}"
                ),
                payload={
                    "previous_risk": previous_level,
                    "risk_level": analysis.risk_level,
                    "risk_score": analysis.risk_score,
                    "connection_buffer_minutes": analysis.connection_buffer_minutes,
                    "recovery": is_recovery,
                    "simulated": not (analysis.inputs or {}).get("is_live", False),
                },
            )
            if notification:
                created.append(notification)

            if user.alternative_alerts:
                candidates = alternatives_by_analysis.get(analysis.id, [])
                feasible = candidates[0] if candidates else None
                if feasible is not None:
                    alt_departure = format_ist_time(
                        feasible.estimated_departure or feasible.scheduled_departure
                    )
                    alt_notification = self.create(
                        user=user,
                        journey=journey,
                        analysis=analysis,
                        notification_type=NotificationType.ALTERNATIVE,
                        severity=NotificationSeverity.INFO,
                        title=f"Alternative: {feasible.timetable.train_number}",
                        message=(
                            f"{feasible.timetable.train_name} departs {interchange.code} at "
                            f"{alt_departure} with a "
                            f"{feasible.transfer_buffer_minutes:+.0f} min buffer. "
                            + (
                                "Live provider timetable."
                                if feasible.is_live
                                else "Simulated timetable."
                            )
                        ),
                        dedupe_key=(
                            f"alternative:{journey.id}:{analysis.from_leg_id}:"
                            f"{analysis.to_leg_id}:{feasible.timetable.train_number}:"
                            f"{feasible.timetable.service_date.isoformat()}"
                        ),
                        payload={
                            "train_number": feasible.timetable.train_number,
                            "train_name": feasible.timetable.train_name,
                            "transfer_buffer_minutes": feasible.transfer_buffer_minutes,
                            "simulated": not feasible.is_live,
                        },
                    )
                    if alt_notification:
                        created.append(alt_notification)

            if user.stale_data_alerts and analysis.is_data_stale:
                stale_notification = self.create(
                    user=user,
                    journey=journey,
                    analysis=analysis,
                    notification_type=NotificationType.STALE_DATA,
                    severity=NotificationSeverity.WARNING,
                    title="Train status is stale",
                    message=(
                        "The latest train status is too old to confirm your connection. "
                        "Fog Mode has marked the risk as unverified."
                    ),
                    dedupe_key=stale_dedupe_key(journey, analysis),
                    payload={"simulated": not (analysis.inputs or {}).get("is_live", False)},
                )
                if stale_notification:
                    created.append(stale_notification)

        return created

    def notify_stale_connections(
        self,
        user: User,
        journey: Journey,
        analyses: list[ConnectionAnalysis],
    ) -> list[Notification]:
        if not user.stale_data_alerts:
            return []
        created: list[Notification] = []
        for analysis in analyses:
            if not analysis.is_data_stale:
                continue
            if getattr(analysis.to_leg, "boarding_confirmed_at", None) is not None:
                continue
            notification = self.create(
                user=user,
                journey=journey,
                analysis=analysis,
                notification_type=NotificationType.STALE_DATA,
                severity=NotificationSeverity.WARNING,
                title="Connection data needs a refresh",
                message=(
                    f"Status data for {analysis.from_leg.train.number} is stale. "
                    "The connection is marked unverified until fresh data arrives."
                ),
                dedupe_key=stale_dedupe_key(journey, analysis),
                payload={"simulated": not (analysis.inputs or {}).get("is_live", False)},
            )
            if notification:
                created.append(notification)
        return created


def stale_dedupe_key(journey: Journey, analysis: ConnectionAnalysis) -> str:
    """Deduplicate one stale-data alert per journey, connection and observation."""
    inputs = analysis.inputs or {}
    observation = inputs.get("data_captured_at") or journey.travel_date.isoformat()
    return (
        f"stale:{journey.id}:{analysis.from_leg_id}:{analysis.to_leg_id}:"
        f"{observation}"
    )


def group_latest_analyses(
    analyses: list[ConnectionAnalysis],
) -> dict[tuple, ConnectionAnalysis]:
    latest: dict[tuple, ConnectionAnalysis] = {}
    for analysis in sorted(analyses, key=lambda item: item.created_at, reverse=True):
        latest.setdefault((analysis.from_leg_id, analysis.to_leg_id), analysis)
    return latest


def notification_counts(db: Session, user_id) -> tuple[int, int]:
    total = len(db.scalars(select(Notification.id).where(Notification.user_id == user_id)).all())
    unread = len(
        db.scalars(
            select(Notification.id).where(
                Notification.user_id == user_id, Notification.read_at.is_(None)
            )
        ).all()
    )
    return total, unread
