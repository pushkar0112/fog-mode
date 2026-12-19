"""Journey monitoring: fetch status, run the risk engine, persist analyses."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.config import settings
from app.core.constants import MonitoringState, RiskLevel
from app.models import (
    AlternativeRecommendation,
    ConnectionAnalysis,
    Journey,
    JourneyLeg,
    Notification,
    TrainStatusSnapshot,
    User,
)
from app.services.alternatives.engine import (
    AlternativeCandidate,
    find_alternatives,
    risk_requires_alternatives,
)
from app.services.notifications.service import NotificationService, group_latest_analyses
from app.services.risk_engine.engine import evaluate_connection, thresholds_from_settings
from app.services.train_data.service import (
    LegRuntime,
    TrainDataService,
    ensure_timetable_train,
)

logger = logging.getLogger(__name__)


@dataclass
class RefreshResult:
    journey: Journey
    runtimes: list[LegRuntime]
    analyses: list[ConnectionAnalysis]
    notifications: list[Notification] = field(default_factory=list)
    alternatives_messages: dict[str, str] = field(default_factory=dict)


def _analysis_load_options():
    return (
        selectinload(ConnectionAnalysis.from_leg).selectinload(JourneyLeg.train),
        selectinload(ConnectionAnalysis.from_leg).selectinload(JourneyLeg.from_station),
        selectinload(ConnectionAnalysis.from_leg).selectinload(JourneyLeg.to_station),
        selectinload(ConnectionAnalysis.to_leg).selectinload(JourneyLeg.train),
        selectinload(ConnectionAnalysis.to_leg).selectinload(JourneyLeg.from_station),
        selectinload(ConnectionAnalysis.to_leg).selectinload(JourneyLeg.to_station),
        selectinload(ConnectionAnalysis.alternatives).selectinload(
            AlternativeRecommendation.train
        ),
        selectinload(ConnectionAnalysis.alternatives).selectinload(
            AlternativeRecommendation.from_station
        ),
        selectinload(ConnectionAnalysis.alternatives).selectinload(
            AlternativeRecommendation.to_station
        ),
    )


def latest_analyses(db: Session, journey_id) -> list[ConnectionAnalysis]:
    """Return the most recent analysis per connection, richly loaded."""
    analyses = db.scalars(
        select(ConnectionAnalysis)
        .where(ConnectionAnalysis.journey_id == journey_id)
        .options(*_analysis_load_options())
        .order_by(ConnectionAnalysis.created_at.desc())
    ).all()
    grouped = group_latest_analyses(list(analyses))
    return sorted(grouped.values(), key=lambda item: item.from_leg.sequence)


def latest_analyses_by_journey(
    db: Session, journey_ids: list[Any]
) -> dict[Any, list[ConnectionAnalysis]]:
    """Batch-load the latest analyses for many journeys with one query set."""
    if not journey_ids:
        return {}
    analyses = db.scalars(
        select(ConnectionAnalysis)
        .where(ConnectionAnalysis.journey_id.in_(journey_ids))
        .options(*_analysis_load_options())
        .order_by(ConnectionAnalysis.created_at.desc())
    ).all()
    by_journey: dict[Any, list[ConnectionAnalysis]] = {}
    for analysis in analyses:
        by_journey.setdefault(analysis.journey_id, []).append(analysis)
    return {
        journey_id: sorted(
            group_latest_analyses(items).values(), key=lambda item: item.from_leg.sequence
        )
        for journey_id, items in by_journey.items()
    }


def _jsonable_context(context) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    return {
        "first_train_number": context.first_train_number,
        "connecting_train_number": context.connecting_train_number,
        "interchange_station_code": context.interchange_station_code,
        "interchange_station_name": context.interchange_station_name,
        "first_train_scheduled_arrival": context.first_train_scheduled_arrival.isoformat(),
        "first_train_estimated_arrival": context.first_train_estimated_arrival.isoformat()
        if context.first_train_estimated_arrival
        else None,
        "connecting_scheduled_departure": context.connecting_scheduled_departure.isoformat(),
        "boarding_cutoff_minutes": context.boarding_cutoff_minutes,
        "platform_transfer_minutes": context.platform_transfer_minutes,
        "transfer_source": context.transfer_source,
        "safety_buffer_minutes": context.safety_buffer_minutes,
        "from_platform": context.from_platform,
        "to_platform": context.to_platform,
        "data_captured_at": context.data_captured_at.isoformat()
        if context.data_captured_at
        else None,
        "data_source": context.data_source,
        "is_live": context.is_live,
        "provider_confidence": context.provider_confidence,
        "first_train_cancelled": context.first_train_cancelled,
        "connecting_train_cancelled": context.connecting_train_cancelled,
        "evaluated_at": context.now.isoformat() if context.now else None,
        "personalisation": context.personalisation,
    }


def _persist_live_snapshots_and_detect_delays(
    db: Session,
    journey: Journey,
    runtimes: list[LegRuntime],
    *,
    notify: bool,
    user: User,
) -> list[Notification]:
    """Persist new live snapshots and emit notifications on newly detected delay increases."""
    notifications: list[Notification] = []
    notification_service = NotificationService(db) if notify else None
    for runtime in runtimes:
        status = runtime.status
        if (
            status is None
            or not status.is_live
            or status.delay_minutes is None
            or status.status.value not in {"on_time", "delayed"}
        ):
            continue
        prev_snapshot = db.scalar(
            select(TrainStatusSnapshot)
            .where(
                TrainStatusSnapshot.train_id == runtime.train.id,
                TrainStatusSnapshot.service_date == runtime.leg.service_date,
            )
            .order_by(TrainStatusSnapshot.captured_at.desc())
            .limit(1)
        )
        old_delay = prev_snapshot.delay_minutes if prev_snapshot else 0
        already_stored = (
            prev_snapshot is not None and prev_snapshot.captured_at == status.captured_at
        )
        if not already_stored:
            snapshot = TrainStatusSnapshot(
                train_id=runtime.train.id,
                service_date=runtime.leg.service_date,
                captured_at=status.captured_at,
                delay_minutes=status.delay_minutes,
                status=status.status.value,
                confidence=status.confidence,
                data_source=status.data_source,
                is_live=True,
                stale_after_seconds=status.stale_after_seconds,
                note=status.note,
                stop_delays=status.stop_delays,
            )
            db.add(snapshot)
            db.flush()

        if (
            notification_service is not None
            and status.delay_minutes is not None
            and status.delay_minutes > old_delay
        ):
            notif = notification_service.notify_delay_increase(
                user,
                journey,
                runtime.leg,
                old_delay=old_delay,
                new_delay=status.delay_minutes,
                status=status.status.value,
                captured_at=status.captured_at,
            )
            if notif is not None:
                notifications.append(notif)
    return notifications


def _update_monitoring_state_after_refresh(
    journey: Journey,
    runtimes: list[LegRuntime],
    analyses: list[ConnectionAnalysis],
    now: datetime,
) -> None:
    """Update monitoring_state and last_monitored_at for monitored journeys."""
    journey.last_monitored_at = now
    if journey.monitoring_state not in {
        MonitoringState.ACTIVE.value,
        MonitoringState.DISRUPTED.value,
    }:
        return
    if runtimes:
        last_arrival = max(
            runtime.estimated_arrival or runtime.scheduled_arrival for runtime in runtimes
        )
        if last_arrival < now:
            journey.monitoring_state = MonitoringState.COMPLETED.value
            return
    disrupted = any(runtime.is_cancelled for runtime in runtimes) or any(
        analysis.risk_level in {RiskLevel.HIGH_RISK.value, RiskLevel.MISSED.value}
        for analysis in analyses
    )
    journey.monitoring_state = (
        MonitoringState.DISRUPTED.value if disrupted else MonitoringState.ACTIVE.value
    )


def refresh_journey(
    db: Session,
    journey: Journey,
    *,
    user: User | None = None,
    now: datetime | None = None,
    notify: bool = True,
    commit: bool = True,
    data_service: TrainDataService | None = None,
) -> RefreshResult:
    """Fetch status and recalculate every connection in a journey.

    A new ``ConnectionAnalysis`` row is appended for each connection so the
    passenger (and demo judge) can see how risk evolved. Notifications are
    deduplicated by risk state.
    """
    now = now or datetime.now(UTC)
    user = user or journey.user
    data_service = data_service or TrainDataService(db)
    legs = sorted(journey.legs, key=lambda leg: leg.sequence)
    runtimes = [data_service.status_for_leg(leg, now=now) for leg in legs]

    existing = db.scalars(
        select(ConnectionAnalysis).where(ConnectionAnalysis.journey_id == journey.id)
    ).all()
    previous = group_latest_analyses(list(existing))

    analyses: list[ConnectionAnalysis] = []
    alternatives_by_analysis: dict[Any, list[AlternativeCandidate]] = {}
    messages: dict[str, str] = {}
    thresholds = thresholds_from_settings(settings)

    for from_runtime, to_runtime in zip(runtimes, runtimes[1:], strict=False):
        from_leg = from_runtime.leg
        to_leg = to_runtime.leg
        context, transfer = data_service.build_connection_context(
            journey,
            from_leg,
            to_leg,
            from_runtime,
            to_runtime,
            user,
            now=now,
        )
        assessment = evaluate_connection(context, thresholds)

        analysis = ConnectionAnalysis(
            journey_id=journey.id,
            from_leg_id=from_leg.id,
            to_leg_id=to_leg.id,
            **assessment.to_analysis_values(),
            inputs={
                **_jsonable_context(context),
                "transfer_estimate_note": transfer.note,
                "connecting_scheduled_departure_original": to_leg.scheduled_departure.isoformat(),
                "connecting_estimated_departure": to_runtime.estimated_departure.isoformat()
                if to_runtime.estimated_departure
                else None,
            },
        )
        db.add(analysis)
        db.flush()

        candidates: list[AlternativeCandidate] = []
        if risk_requires_alternatives(assessment.risk_level.value):
            personalisation = context.personalisation or {}
            profile_payload = personalisation.get("profile") or {}
            walking_override = (
                personalisation.get("walking_minutes")
                if personalisation.get("walking_overridden")
                else None
            )
            result = find_alternatives(
                db,
                data_service,
                from_leg,
                to_leg,
                from_runtime,
                user,
                now=now,
                walking_override_minutes=walking_override,
                boarding_allowance_minutes=context.boarding_cutoff_minutes,
                safety_buffer_minutes=context.safety_buffer_minutes,
                profile_name=profile_payload.get("name"),
            )
            candidates = result.candidates
            messages[str(analysis.id)] = result.message
            analysis.inputs = {
                **(analysis.inputs or {}),
                "alternatives_message": result.message,
            }
            for candidate in candidates:
                candidate_train = ensure_timetable_train(db, candidate.timetable)
                alternative = AlternativeRecommendation(
                    analysis_id=analysis.id,
                    train_id=candidate_train.id,
                    from_station_id=from_leg.to_station_id,
                    to_station_id=to_leg.to_station_id,
                    service_date=candidate.timetable.service_date,
                    scheduled_departure=candidate.scheduled_departure,
                    scheduled_arrival=candidate.scheduled_arrival,
                    estimated_departure=candidate.estimated_departure,
                    estimated_arrival=candidate.estimated_arrival,
                    transfer_buffer_minutes=candidate.transfer_buffer_minutes,
                    walking_requirement_minutes=candidate.walking_minutes,
                    boarding_allowance_minutes=candidate.boarding_allowance_minutes,
                    safety_buffer_minutes=candidate.safety_buffer_minutes,
                    personalised_required_minutes=candidate.personalised_required_minutes,
                    waiting_minutes=candidate.waiting_minutes,
                    data_basis=candidate.data_basis,
                    additional_transfers=candidate.additional_transfers,
                    data_freshness_seconds=candidate.data_freshness_seconds,
                    feasibility=candidate.feasibility.value,
                    rank=candidate.rank,
                    reason=candidate.reason,
                    data_source=candidate.data_source,
                    is_live=candidate.is_live,
                )
                db.add(alternative)
        alternatives_by_analysis[analysis.id] = candidates
        analyses.append(analysis)

    db.flush()

    notifications: list[Notification] = []
    notifications.extend(
        _persist_live_snapshots_and_detect_delays(
            db, journey, runtimes, notify=notify, user=user
        )
    )
    if notify:
        notification_service = NotificationService(db)
        notifications.extend(
            notification_service.notify_risk_changes(
                user, journey, previous, analyses, alternatives_by_analysis
            )
        )
        notifications.extend(notification_service.notify_stale_connections(user, journey, analyses))

    _update_monitoring_state_after_refresh(journey, runtimes, analyses, now)

    if commit:
        db.commit()
        for analysis in analyses:
            db.refresh(analysis)

    logger.info(
        "journey_refreshed",
        extra={
            "journey_id": str(journey.id),
            "analyses": len(analyses),
            "notifications": len(notifications),
        },
    )
    return RefreshResult(
        journey=journey,
        runtimes=runtimes,
        analyses=analyses,
        notifications=notifications,
        alternatives_messages=messages,
    )


def refresh_all_active_journeys(
    db: Session, *, now: datetime | None = None, user_id: Any | None = None
) -> list[RefreshResult]:
    """Batch entry point used by the monitoring worker and demo refresh."""
    query = (
        select(Journey)
        .where(Journey.status == "active")
        .options(
            selectinload(Journey.user),
            selectinload(Journey.legs).selectinload(JourneyLeg.train),
            selectinload(Journey.legs).selectinload(JourneyLeg.from_station),
            selectinload(Journey.legs).selectinload(JourneyLeg.to_station),
        )
    )
    if user_id is not None:
        query = query.where(Journey.user_id == user_id)
    journeys = db.scalars(query).all()
    results: list[RefreshResult] = []
    for journey in journeys:
        try:
            results.append(refresh_journey(db, journey, now=now, commit=True))
        except Exception:  # keep one bad journey from stopping the batch
            db.rollback()
            logger.exception("journey_refresh_failed", extra={"journey_id": str(journey.id)})
    return results
