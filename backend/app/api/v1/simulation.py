"""Local demonstration controls.

These endpoints mutate simulated running status only. They are disabled when
APP_ENV=production and never touch a live provider.
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy import delete, select

from app.api.deps import CurrentUser, DbSession
from app.api.serializers import journey_detail
from app.core.config import settings
from app.core.constants import RISK_SEVERITY, DataSource, RiskLevel, TrainStatus
from app.core.errors import AppError, NotFoundError
from app.models import Journey, JourneyLeg, Notification, TrainStatusSnapshot
from app.schemas.notification import NotificationOut
from app.schemas.simulation import (
    DelaySimulationRequest,
    DemoJourneyInfo,
    DemoStatusOut,
    RefreshAllOut,
    ScenarioInfo,
    ScenarioRequest,
    SimulationResult,
)
from app.services.journeys import get_journey
from app.services.monitor import latest_analyses, refresh_all_active_journeys, refresh_journey
from app.services.notifications.service import NotificationService
from app.services.train_data.service import TrainDataService

SCENARIOS: dict[str, ScenarioInfo] = {
    "A": ScenarioInfo(
        id="A",
        label="Safe connection",
        delay_minutes=0,
        expected_risk="safe",
        description="First train on time with ample transfer buffer.",
    ),
    "B": ScenarioInfo(
        id="B",
        label="Caution",
        delay_minutes=45,
        expected_risk="caution",
        description="Moderate delay leaves a tight but usable transfer.",
    ),
    "C": ScenarioInfo(
        id="C",
        label="High risk",
        delay_minutes=75,
        expected_risk="high_risk",
        description="Major delay makes the transfer unlikely.",
    ),
    "D": ScenarioInfo(
        id="D",
        label="Missed connection",
        delay_minutes=95,
        expected_risk="missed",
        description="Arrival is after the onward train's boarding cutoff.",
    ),
}


def require_simulation_enabled() -> None:
    if settings.app_env.lower() == "production":
        raise AppError(
            "Simulation controls are disabled in production.",
            status_code=403,
            code="simulation_disabled",
        )


router = APIRouter(
    prefix="/simulation",
    tags=["simulation"],
)


def _owned_journey(db, user, journey_id: UUID) -> Journey:
    journey = get_journey(db, journey_id)
    if journey.user_id != user.id:
        raise NotFoundError("Journey not found.", code="journey_not_found")
    return journey


def _apply_status(
    db,
    user,
    journey: Journey,
    payload: DelaySimulationRequest,
    *,
    scenario: str | None = None,
) -> dict:
    now = datetime.now(UTC)
    legs = sorted(journey.legs, key=lambda leg: leg.sequence)
    if not legs:
        raise AppError("Journey has no legs.", status_code=422, code="journey_has_no_legs")

    target: JourneyLeg = legs[0]
    if payload.train_number:
        match = next(
            (leg for leg in legs if leg.train.number.upper() == payload.train_number.upper()),
            None,
        )
        if match is None:
            raise AppError(
                f"Train {payload.train_number.upper()} is not part of this journey.",
                status_code=404,
                code="train_not_in_journey",
            )
        target = match

    data_service = TrainDataService(db)
    previous_status = data_service.provider.get_running_status(
        target.train.number, target.service_date
    )
    old_delay = previous_status.delay_minutes if previous_status else 0

    captured_at = payload.captured_at or now
    status_value = payload.status or (
        TrainStatus.DELAYED.value if payload.delay_minutes > 0 else TrainStatus.ON_TIME.value
    )
    # Demo controls are authoritative: replace prior snapshots for this service
    # so an intentionally stale injected timestamp is actually the newest record
    # and produces the stale-data behaviour being demonstrated.
    db.execute(
        delete(TrainStatusSnapshot).where(
            TrainStatusSnapshot.train_id == target.train_id,
            TrainStatusSnapshot.service_date == target.service_date,
        )
    )
    db.flush()
    snapshot = TrainStatusSnapshot(
        train_id=target.train_id,
        service_date=target.service_date,
        captured_at=captured_at,
        delay_minutes=payload.delay_minutes,
        status=status_value,
        confidence=payload.confidence,
        data_source=DataSource.SIMULATED.value,
        is_live=False,
        stale_after_seconds=payload.stale_after_seconds or settings.risk_stale_data_seconds,
        stop_delays=payload.stop_delays,
        note=payload.note
        or f"Simulated delay injected via demo controls (scenario {scenario or 'custom'}).",
    )
    db.add(snapshot)
    db.flush()

    result = refresh_journey(db, journey, user=user, now=now, notify=True, commit=False)

    notifications: list[Notification] = list(result.notifications)
    delay_notification = NotificationService(db).notify_delay_increase(
        user,
        journey,
        target,
        old_delay=old_delay,
        new_delay=payload.delay_minutes,
        status=status_value,
        captured_at=captured_at,
    )
    if delay_notification:
        notifications.append(delay_notification)
    db.commit()

    for notification in notifications:
        db.refresh(notification)
    db.refresh(journey)

    return {
        "journey": journey_detail(db, journey),
        "notifications_created": [NotificationOut.model_validate(item) for item in notifications],
        "scenario": scenario,
        "simulated_at": now,
        "message": (
            f"Applied simulated {payload.delay_minutes}-minute delay to "
            f"{target.train.number}. Risk recalculated from simulated data."
        ),
    }


@router.post("/journeys/{journey_id}/delay", response_model=SimulationResult)
def simulate_delay(
    db: DbSession,
    user: CurrentUser,
    journey_id: UUID,
    payload: DelaySimulationRequest,
    _: None = Depends(require_simulation_enabled),
) -> dict:
    journey = _owned_journey(db, user, journey_id)
    return _apply_status(db, user, journey, payload)


@router.post("/journeys/{journey_id}/scenario", response_model=SimulationResult)
def apply_scenario(
    db: DbSession,
    user: CurrentUser,
    journey_id: UUID,
    payload: ScenarioRequest,
    _: None = Depends(require_simulation_enabled),
) -> dict:
    journey = _owned_journey(db, user, journey_id)
    scenario = SCENARIOS[payload.scenario]
    request = DelaySimulationRequest(
        delay_minutes=scenario.delay_minutes,
        confidence=0.9,
        status=(
            TrainStatus.ON_TIME.value if scenario.delay_minutes == 0 else TrainStatus.DELAYED.value
        ),
        note=f"Demo scenario {scenario.id}: {scenario.label}.",
    )
    return _apply_status(db, user, journey, request, scenario=payload.scenario)


@router.post("/journeys/{journey_id}/reset", response_model=SimulationResult)
def reset_journey(
    db: DbSession,
    user: CurrentUser,
    journey_id: UUID,
    _: None = Depends(require_simulation_enabled),
) -> dict:
    journey = _owned_journey(db, user, journey_id)
    request = DelaySimulationRequest(
        delay_minutes=0,
        confidence=0.9,
        status=TrainStatus.ON_TIME.value,
        note="Simulated delay reset to on-time.",
    )
    return _apply_status(db, user, journey, request)


@router.get("/scenarios", response_model=list[ScenarioInfo])
def list_scenarios() -> list[ScenarioInfo]:
    return list(SCENARIOS.values())


@router.get("/demo", response_model=DemoStatusOut)
def demo_status(db: DbSession, user: CurrentUser) -> dict:
    scenarios: list[DemoJourneyInfo] = []
    for scenario in SCENARIOS.values():
        journey = db.scalar(
            select(Journey)
            .where(
                Journey.user_id == user.id,
                Journey.name.ilike(f"%Scenario {scenario.id}%"),
            )
            .order_by(Journey.created_at.desc())
            .limit(1)
        )
        if journey is None:
            continue
        analyses = latest_analyses(db, journey.id)
        worst = max(
            (analysis.risk_level for analysis in analyses),
            key=lambda level: RISK_SEVERITY.get(level, 0),
            default=RiskLevel.UNKNOWN.value,
        )
        delay = 0
        legs = sorted(journey.legs, key=lambda leg: leg.sequence)
        if legs:
            status = TrainDataService(db).provider.get_running_status(
                legs[0].train.number, legs[0].service_date
            )
            delay = status.delay_minutes if status else 0
        scenarios.append(
            DemoJourneyInfo(
                scenario=scenario.id,
                label=scenario.label,
                expected_risk=scenario.expected_risk,
                journey_id=str(journey.id),
                journey_name=journey.name,
                delay_minutes=delay,
                current_risk=worst,
            )
        )
    return {
        "scenarios": scenarios,
        "provider_note": (
            "Every value on this page comes from the local simulation provider. "
            "No live railway API is configured."
        ),
        "generated_at": datetime.now(UTC),
    }


@router.post("/refresh", response_model=RefreshAllOut)
def refresh_all(
    db: DbSession,
    user: CurrentUser,
    _: None = Depends(require_simulation_enabled),
) -> dict:
    now = datetime.now(UTC)
    results = refresh_all_active_journeys(db, now=now, user_id=user.id)
    notification_count = sum(len(result.notifications) for result in results)
    return {
        "refreshed_journeys": len(results),
        "notifications_created": notification_count,
        "failures": 0,
        "generated_at": now,
        "message": (
            f"Refreshed {len(results)} active journey(s) from the simulated provider and "
            f"created {notification_count} new notification(s)."
        ),
    }
