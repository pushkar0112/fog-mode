"""Journey monitoring lifecycle controls, adaptive polling, and background scheduler."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import socket
import threading
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, selectinload

from app.core.config import settings
from app.core.constants import JourneyStatus, MonitoringState
from app.core.errors import AppError
from app.core.logging import request_id_ctx
from app.db.session import SessionLocal
from app.models import Journey, JourneyLeg, MonitoringSchedulerState
from app.services.monitor import RefreshResult, refresh_journey
from app.services.notifications.service import notification_event_payload
from app.services.train_data.quota import QuotaExhaustedError, RailRadarQuotaManager
from app.services.train_data.railradar import RailRadarProvider, get_shared_quota_manager
from app.services.train_data.service import TrainDataService

logger = logging.getLogger(__name__)

_INFLIGHT_LOCK = threading.Lock()
_INFLIGHT_JOURNEYS: set[str] = set()
_SCHEDULER_ROW_ID = "default"


@dataclass
class MonitoringRunSummary:
    eligible: int = 0
    checked: int = 0
    skipped_interval: int = 0
    skipped_completed: int = 0
    skipped_inflight: int = 0
    skipped_locked: bool = False
    stopped_quota: bool = False
    errors: int = 0
    lease_lost: bool = False
    cycle_id: str = ""
    refreshed_journey_ids: list[str] = field(default_factory=list)
    notifications: list[dict[str, Any]] = field(default_factory=list)
    quota: dict[str, Any] = field(default_factory=dict)


def is_journey_completed(journey: Journey, now: datetime) -> bool:
    """Return True if all legs of the journey have already arrived."""
    if journey.status in {JourneyStatus.COMPLETED.value, JourneyStatus.CANCELLED.value}:
        return True
    if not journey.legs:
        return False
    last_arrival = max(leg.scheduled_arrival for leg in journey.legs)
    return last_arrival < now


def _interchange_priority_key(journey: Journey, now: datetime) -> tuple[int, float]:
    """Order journeys by proximity to their next interchange or departure."""
    legs = sorted(journey.legs, key=lambda leg: leg.sequence)
    if not legs:
        return (2, float("inf"))
    for leg in legs[:-1]:
        if leg.scheduled_arrival >= now:
            return (0, (leg.scheduled_arrival - now).total_seconds())
    for leg in legs:
        if leg.scheduled_departure >= now:
            return (1, (leg.scheduled_departure - now).total_seconds())
    return (2, float("inf"))


def _effective_poll_interval(journey: Journey, now: datetime, base_interval: int) -> int:
    """Use a longer poll interval for journeys far from their next interchange."""
    _, seconds_away = _interchange_priority_key(journey, now)
    far_threshold_seconds = max(0.0, settings.monitoring_far_interchange_hours * 3600.0)
    if seconds_away > far_threshold_seconds:
        return max(base_interval, settings.monitoring_far_poll_interval_seconds)
    return base_interval


# --------------------------------------------------------- lifecycle controls
def activate_monitoring(
    db: Session, journey: Journey, *, now: datetime | None = None
) -> Journey:
    now = now or datetime.now(UTC)
    if journey.status != JourneyStatus.ACTIVE.value or is_journey_completed(journey, now):
        raise AppError(
            "Cannot activate monitoring for a completed or cancelled journey.",
            status_code=422,
            code="journey_not_monitorable",
        )
    journey.monitoring_state = MonitoringState.ACTIVE.value
    db.commit()
    db.refresh(journey)
    return journey


def pause_monitoring(db: Session, journey: Journey) -> Journey:
    if journey.monitoring_state not in {
        MonitoringState.ACTIVE.value,
        MonitoringState.DISRUPTED.value,
    }:
        raise AppError(
            "Only active or disrupted monitoring can be paused.",
            status_code=422,
            code="invalid_monitoring_transition",
        )
    journey.monitoring_state = MonitoringState.PAUSED.value
    db.commit()
    db.refresh(journey)
    return journey


def resume_monitoring(
    db: Session, journey: Journey, *, now: datetime | None = None
) -> Journey:
    now = now or datetime.now(UTC)
    if journey.status != JourneyStatus.ACTIVE.value or is_journey_completed(journey, now):
        raise AppError(
            "Cannot resume monitoring for a completed or cancelled journey.",
            status_code=422,
            code="journey_not_monitorable",
        )
    if journey.monitoring_state != MonitoringState.PAUSED.value:
        raise AppError(
            "Only paused monitoring can be resumed.",
            status_code=422,
            code="invalid_monitoring_transition",
        )
    journey.monitoring_state = MonitoringState.ACTIVE.value
    db.commit()
    db.refresh(journey)
    return journey


def stop_monitoring(db: Session, journey: Journey) -> Journey:
    journey.monitoring_state = MonitoringState.NOT_MONITORED.value
    db.commit()
    db.refresh(journey)
    return journey


# ----------------------------------------------------------- quota scheduler
def run_monitoring_cycle(
    db: Session,
    *,
    now: datetime | None = None,
    force: bool = False,
    poll_interval_seconds: int | None = None,
    user_id: Any | None = None,
    data_service: TrainDataService | None = None,
    should_stop: Callable[[], bool] | None = None,
    lease_renew_fn: Callable[[], bool | None] | None = None,
    cycle_id: str | None = None,
) -> MonitoringRunSummary:
    """Poll monitored journeys according to priority, adaptive interval, and API quota."""
    now = now or datetime.now(UTC)
    resolved_cycle_id = cycle_id or uuid.uuid4().hex[:12]
    base_interval = (
        settings.railradar_poll_interval_seconds
        if poll_interval_seconds is None
        else max(1, poll_interval_seconds)
    )
    service = data_service or TrainDataService(db)
    is_railradar = isinstance(service.provider, RailRadarProvider)
    quota_manager = service.provider.quota if is_railradar else get_shared_quota_manager()

    query = (
        select(Journey)
        .where(
            Journey.status == JourneyStatus.ACTIVE.value,
            Journey.monitoring_state.in_(
                [MonitoringState.ACTIVE.value, MonitoringState.DISRUPTED.value]
            ),
        )
        .options(
            selectinload(Journey.user),
            selectinload(Journey.legs).selectinload(JourneyLeg.train),
            selectinload(Journey.legs).selectinload(JourneyLeg.from_station),
            selectinload(Journey.legs).selectinload(JourneyLeg.to_station),
        )
    )
    if user_id is not None:
        query = query.where(Journey.user_id == user_id)

    journeys = sorted(
        db.scalars(query).all(),
        key=lambda j: _interchange_priority_key(j, now),
    )

    summary = MonitoringRunSummary(eligible=len(journeys), cycle_id=resolved_cycle_id)
    for journey in journeys:
        if should_stop is not None and should_stop():
            break
        if lease_renew_fn is not None and lease_renew_fn() is False:
            summary.lease_lost = True
            logger.warning(
                "monitoring_cycle_lease_lost",
                extra={"cycle_id": resolved_cycle_id, "eligible": summary.eligible},
            )
            break
        if is_journey_completed(journey, now):
            journey.monitoring_state = MonitoringState.COMPLETED.value
            db.commit()
            summary.skipped_completed += 1
            continue

        effective_interval = (
            base_interval
            if poll_interval_seconds is not None
            else _effective_poll_interval(journey, now, base_interval)
        )
        if (
            not force
            and journey.last_monitored_at is not None
            and (now - journey.last_monitored_at).total_seconds() < effective_interval
        ):
            summary.skipped_interval += 1
            continue

        if is_railradar:
            try:
                quota_manager.check_quota(essential=True, now=now)
            except QuotaExhaustedError as exc:
                summary.stopped_quota = True
                logger.warning(
                    "monitoring_cycle_quota_exhausted",
                    extra={"cycle_id": resolved_cycle_id, "reason": exc.scope},
                )
                break

        jid = str(journey.id)
        with _INFLIGHT_LOCK:
            if jid in _INFLIGHT_JOURNEYS:
                summary.skipped_inflight += 1
                continue
            _INFLIGHT_JOURNEYS.add(jid)

        try:
            result: RefreshResult = refresh_journey(
                db,
                journey,
                now=now,
                notify=True,
                commit=True,
                data_service=service,
            )
            summary.checked += 1
            summary.refreshed_journey_ids.append(str(result.journey.id))
            for notification in result.notifications:
                summary.notifications.append(notification_event_payload(notification))
        except QuotaExhaustedError as exc:
            db.rollback()
            summary.stopped_quota = True
            logger.warning(
                "monitoring_cycle_quota_exhausted",
                extra={"cycle_id": resolved_cycle_id, "journey_id": jid, "reason": exc.scope},
            )
            break
        except Exception:
            db.rollback()
            summary.errors += 1
            logger.exception(
                "monitoring_cycle_journey_failed",
                extra={"journey_id": jid, "cycle_id": resolved_cycle_id},
            )
        finally:
            with _INFLIGHT_LOCK:
                _INFLIGHT_JOURNEYS.discard(jid)

    summary.quota = quota_manager.snapshot(now=now)
    return summary


# ------------------------------------------------ DB-locked multi-worker cycle
def _ensure_scheduler_row_for_update(
    db: Session, now: datetime
) -> MonitoringSchedulerState:
    stmt = (
        pg_insert(MonitoringSchedulerState)
        .values(
            id=_SCHEDULER_ROW_ID,
            is_running=False,
            last_eligible_count=0,
            last_checked_count=0,
            last_skipped_count=0,
            last_stopped_quota=False,
            updated_at=now,
        )
        .on_conflict_do_nothing(index_elements=["id"])
    )
    db.execute(stmt)
    row = db.scalar(
        select(MonitoringSchedulerState)
        .where(MonitoringSchedulerState.id == _SCHEDULER_ROW_ID)
        .with_for_update()
    )
    assert row is not None
    return row


def _renew_lease(
    session_factory: Callable[[], Session],
    worker_id: str,
    lease_seconds: int,
) -> bool:
    """Renew the cycle lease; return False when ownership is lost or unverifiable."""
    now = datetime.now(UTC)
    try:
        with session_factory() as db:
            row = _ensure_scheduler_row_for_update(db, now)
            if row.worker_id != worker_id:
                logger.warning(
                    "scheduler_lease_renew_rejected", extra={"worker_id": worker_id}
                )
                return False
            row.lease_expires_at = now + timedelta(seconds=max(10, lease_seconds))
            row.updated_at = now
            db.commit()
            return True
    except SQLAlchemyError:
        logger.warning("scheduler_lease_renew_failed", extra={"worker_id": worker_id})
        return False


def run_locked_monitoring_cycle(
    *,
    session_factory: Callable[[], Session] = SessionLocal,
    worker_id: str | None = None,
    lease_seconds: int = 120,
    cycle_interval_seconds: int | None = None,
    now: datetime | None = None,
    force: bool = False,
    user_id: Any | None = None,
    data_service: TrainDataService | None = None,
    should_stop: Callable[[], bool] | None = None,
) -> MonitoringRunSummary:
    """Execute one monitoring cycle guarded by a PostgreSQL lease lock."""
    now = (now or datetime.now(UTC)).astimezone(UTC)
    resolved_worker = worker_id or f"{socket.gethostname()}:{os.getpid()}:{uuid.uuid4().hex[:6]}"
    interval = (
        settings.monitoring_cycle_interval_seconds
        if cycle_interval_seconds is None
        else max(1, cycle_interval_seconds)
    )
    cycle_id = uuid.uuid4().hex[:12]

    with session_factory() as db:
        row = _ensure_scheduler_row_for_update(db, now)
        if row.lease_expires_at is not None and row.lease_expires_at > now:
            logger.info(
                "monitoring_cycle_skipped_locked",
                extra={"worker_id": resolved_worker, "cycle_id": cycle_id},
            )
            return MonitoringRunSummary(
                skipped_locked=True,
                cycle_id=cycle_id,
                quota=get_shared_quota_manager().snapshot(now=now),
            )
        row.worker_id = resolved_worker
        row.lease_expires_at = now + timedelta(seconds=max(10, lease_seconds))
        row.last_cycle_started_at = now
        row.updated_at = now
        db.commit()

    token = request_id_ctx.set(f"cycle-{cycle_id}")
    logger.info(
        "monitoring_cycle_started",
        extra={"worker_id": resolved_worker, "cycle_id": cycle_id},
    )
    error_message: str | None = None
    summary = MonitoringRunSummary(cycle_id=cycle_id)
    try:
        with session_factory() as db:
            summary = run_monitoring_cycle(
                db,
                now=now,
                force=force,
                user_id=user_id,
                data_service=data_service,
                should_stop=should_stop,
                lease_renew_fn=lambda: _renew_lease(
                    session_factory, resolved_worker, lease_seconds
                ),
                cycle_id=cycle_id,
            )
    except Exception as exc:
        error_message = f"{type(exc).__name__}: {str(exc)[:300]}"
        logger.exception(
            "background_monitoring_cycle_failed",
            extra={"worker_id": resolved_worker, "cycle_id": cycle_id},
        )
    finally:
        finished_at = datetime.now(UTC)
        skipped_total = (
            summary.skipped_interval + summary.skipped_completed + summary.skipped_inflight
        )
        try:
            with session_factory() as db:
                row = _ensure_scheduler_row_for_update(db, finished_at)
                if row.worker_id == resolved_worker:
                    row.lease_expires_at = None
                    row.last_cycle_completed_at = finished_at
                    row.next_cycle_at = finished_at + timedelta(seconds=interval)
                    row.last_eligible_count = summary.eligible
                    row.last_checked_count = summary.checked
                    row.last_skipped_count = skipped_total
                    row.last_stopped_quota = summary.stopped_quota
                    resolved_error = error_message
                    if resolved_error is None and summary.errors:
                        resolved_error = f"{summary.errors} journey refresh error(s)"
                    if resolved_error is None and summary.lease_lost:
                        resolved_error = "scheduler lease lost during cycle"
                    row.last_error = resolved_error
                    row.updated_at = finished_at
                    db.commit()
                else:
                    logger.warning(
                        "scheduler_cycle_owner_changed",
                        extra={"worker_id": resolved_worker, "cycle_id": cycle_id},
                    )
        except SQLAlchemyError:
            logger.exception(
                "scheduler_state_update_failed",
                extra={"worker_id": resolved_worker, "cycle_id": cycle_id},
            )
        logger.info(
            "monitoring_cycle_finished",
            extra={
                "worker_id": resolved_worker,
                "cycle_id": cycle_id,
                "eligible": summary.eligible,
                "checked": summary.checked,
                "skipped": skipped_total,
                "errors": summary.errors,
                "stopped_quota": summary.stopped_quota,
                "lease_lost": summary.lease_lost,
            },
        )
        request_id_ctx.reset(token)

    return summary


class BackgroundMonitoringScheduler:
    """Asyncio background loop integrated with FastAPI lifespan."""

    def __init__(
        self,
        *,
        session_factory: Callable[[], Session] = SessionLocal,
        cycle_interval_seconds: int | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._cycle_interval_seconds = cycle_interval_seconds
        self._worker_id = f"{socket.gethostname()}:{os.getpid()}:{uuid.uuid4().hex[:6]}"
        self._task: asyncio.Task[None] | None = None
        self._stop_event: asyncio.Event | None = None
        self._running = False

    @property
    def is_running(self) -> bool:
        return self._running and self._task is not None and not self._task.done()

    @property
    def interval_seconds(self) -> int:
        if self._cycle_interval_seconds is not None:
            return max(1, self._cycle_interval_seconds)
        return max(1, settings.monitoring_cycle_interval_seconds)

    def _set_running_state(self, running: bool) -> None:
        now = datetime.now(UTC)
        try:
            with self._session_factory() as db:
                row = _ensure_scheduler_row_for_update(db, now)
                row.is_running = running
                if running:
                    row.next_cycle_at = now + timedelta(seconds=self.interval_seconds)
                elif row.worker_id == self._worker_id:
                    row.lease_expires_at = None
                row.updated_at = now
                db.commit()
        except SQLAlchemyError:
            logger.warning("scheduler_running_state_persist_failed")

    async def start(self) -> None:
        if self.is_running:
            return
        self._stop_event = asyncio.Event()
        self._running = True
        await asyncio.to_thread(self._set_running_state, True)
        self._task = asyncio.create_task(self._loop(), name="fogmode-monitoring-scheduler")
        logger.info(
            "monitoring_scheduler_started",
            extra={"interval_seconds": self.interval_seconds, "worker_id": self._worker_id},
        )

    async def stop(self) -> None:
        self._running = False
        if self._stop_event is not None:
            self._stop_event.set()
        if self._task is not None:
            try:
                await asyncio.wait_for(self._task, timeout=5.0)
            except TimeoutError:
                self._task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await self._task
            finally:
                self._task = None
        await asyncio.to_thread(self._set_running_state, False)
        logger.info("monitoring_scheduler_stopped", extra={"worker_id": self._worker_id})

    async def _loop(self) -> None:
        assert self._stop_event is not None
        while not self._stop_event.is_set():
            wait_seconds = float(self.interval_seconds)
            try:
                summary = await asyncio.to_thread(
                    run_locked_monitoring_cycle,
                    session_factory=self._session_factory,
                    worker_id=self._worker_id,
                    cycle_interval_seconds=self.interval_seconds,
                    should_stop=self._stop_event.is_set,
                )
                if summary.skipped_locked:
                    # Retry sooner after a crash or competing worker leaves a lease.
                    wait_seconds = min(wait_seconds, 5.0)
            except Exception:
                logger.exception(
                    "monitoring_scheduler_loop_error", extra={"worker_id": self._worker_id}
                )
            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=wait_seconds)
            except TimeoutError:
                continue


background_scheduler = BackgroundMonitoringScheduler()


def get_scheduler_diagnostics(
    db: Session,
    *,
    quota_manager: RailRadarQuotaManager | None = None,
) -> dict[str, Any]:
    """Return safe scheduler and quota observability diagnostics."""
    now = datetime.now(UTC)
    eligible_count = (
        db.scalar(
            select(func.count(Journey.id)).where(
                Journey.status == JourneyStatus.ACTIVE.value,
                Journey.monitoring_state.in_(
                    [MonitoringState.ACTIVE.value, MonitoringState.DISRUPTED.value]
                ),
            )
        )
        or 0
    )
    row = db.get(MonitoringSchedulerState, _SCHEDULER_ROW_ID)
    quota = (quota_manager or get_shared_quota_manager()).snapshot(now=now)
    lease_active = bool(row and row.lease_expires_at and row.lease_expires_at > now)
    return {
        "running": background_scheduler.is_running or bool(row and row.is_running),
        "lease_active": lease_active,
        "lease_expires_at": (
            row.lease_expires_at.isoformat() if row and row.lease_expires_at else None
        ),
        "worker_id": row.worker_id if row else None,
        "cycle_interval_seconds": background_scheduler.interval_seconds,
        "last_cycle_started_at": (
            row.last_cycle_started_at.isoformat() if row and row.last_cycle_started_at else None
        ),
        "last_cycle_completed_at": (
            row.last_cycle_completed_at.isoformat()
            if row and row.last_cycle_completed_at
            else None
        ),
        "next_cycle_at": row.next_cycle_at.isoformat() if row and row.next_cycle_at else None,
        "eligible_journeys": int(eligible_count),
        "last_eligible": row.last_eligible_count if row else 0,
        "last_checked": row.last_checked_count if row else 0,
        "last_skipped": row.last_skipped_count if row else 0,
        "stopped_quota": row.last_stopped_quota if row else False,
        "last_error": row.last_error if row else None,
        "quota": quota,
    }
