"""Tests for automatic background monitoring scheduler, DB lease locking, and recovery."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import httpx

from app.core.constants import MonitoringState
from app.db.seed import ensure_demo_user, upsert_stations, upsert_trains
from app.db.session import SessionLocal
from app.models import Journey, JourneyLeg, MonitoringSchedulerState, TrainStatusSnapshot
from app.services.monitoring_scheduler import (
    BackgroundMonitoringScheduler,
    activate_monitoring,
    get_scheduler_diagnostics,
    pause_monitoring,
    run_locked_monitoring_cycle,
    run_monitoring_cycle,
    stop_monitoring,
)
from app.services.train_data.quota import RailRadarQuotaManager
from app.services.train_data.railradar import RailRadarProvider
from app.services.train_data.railradar_client import RailRadarClient
from app.services.train_data.service import TrainDataService

IST = ZoneInfo("Asia/Kolkata")


def _create_journey(db, *, now: datetime, hours_ahead: float, name: str) -> Journey:
    user = ensure_demo_user(db)
    stations = upsert_stations(db)
    trains = {t.number: t for t in upsert_trains(db, stations)}
    dep1 = now + timedelta(hours=hours_ahead)
    arr1 = dep1 + timedelta(hours=2)
    dep2 = arr1 + timedelta(minutes=90)
    arr2 = dep2 + timedelta(hours=2)

    journey = Journey(
        user_id=user.id,
        name=name,
        travel_date=dep1.astimezone(IST).date(),
        status="active",
        monitoring_state=MonitoringState.NOT_MONITORED.value,
    )
    db.add(journey)
    db.flush()

    db.add_all(
        [
            JourneyLeg(
                journey_id=journey.id,
                train_id=trains["FM1001"].id,
                from_station_id=stations["SBC"].id,
                to_station_id=stations["MAS"].id,
                sequence=0,
                service_date=dep1.astimezone(IST).date(),
                scheduled_departure=dep1,
                scheduled_arrival=arr1,
            ),
            JourneyLeg(
                journey_id=journey.id,
                train_id=trains["FM2001"].id,
                from_station_id=stations["MAS"].id,
                to_station_id=stations["BZA"].id,
                sequence=1,
                service_date=dep2.astimezone(IST).date(),
                scheduled_departure=dep2,
                scheduled_arrival=arr2,
            ),
        ]
    )
    db.commit()
    db.refresh(journey)
    return journey


def test_scheduler_startup_automatic_cycle_and_graceful_shutdown(db):
    now = datetime.now(UTC)
    journey = _create_journey(db, now=now, hours_ahead=2, name="Auto Cycle Journey")
    activate_monitoring(db, journey, now=now)

    async def exercise():
        scheduler = BackgroundMonitoringScheduler(cycle_interval_seconds=60)
        await scheduler.start()
        assert scheduler.is_running is True
        # Give the background task a moment to execute its initial cycle.
        for _ in range(30):
            await asyncio.sleep(0.05)
            with SessionLocal() as check_db:
                row = check_db.get(MonitoringSchedulerState, "default")
                if row and row.last_cycle_completed_at is not None:
                    break
        await scheduler.stop()
        assert scheduler.is_running is False

    asyncio.run(exercise())

    db.expire_all()
    diag = get_scheduler_diagnostics(db)
    assert diag["running"] is False
    assert diag["last_cycle_started_at"] is not None
    assert diag["last_cycle_completed_at"] is not None
    assert diag["next_cycle_at"] is not None
    assert diag["last_checked"] >= 1
    assert diag["last_error"] is None
    db.delete(db.get(Journey, journey.id))
    db.commit()


def test_multi_worker_lease_prevents_overlapping_cycles_and_recovers_expired_lease(db):
    now = datetime(2026, 12, 17, 12, 0, tzinfo=UTC)
    journey = _create_journey(db, now=now, hours_ahead=2, name="Worker Lease Journey")
    activate_monitoring(db, journey, now=now)

    # Worker A holds an active lease -> Worker B must skip cleanly.
    db.add(
        MonitoringSchedulerState(
            id="default",
            is_running=True,
            worker_id="worker-a",
            lease_expires_at=now + timedelta(seconds=60),
            updated_at=now,
        )
    )
    db.commit()

    skipped = run_locked_monitoring_cycle(worker_id="worker-b", now=now)
    assert skipped.skipped_locked is True
    assert skipped.checked == 0

    # Simulate crashed worker / app restart: lease is expired -> Worker B takes over.
    row = db.get(MonitoringSchedulerState, "default")
    assert row is not None
    row.lease_expires_at = now - timedelta(seconds=5)
    db.commit()

    recovered = run_locked_monitoring_cycle(worker_id="worker-b", now=now)
    assert recovered.skipped_locked is False
    assert recovered.checked == 1
    db.delete(db.get(Journey, journey.id))
    db.commit()


def test_adaptive_polling_throttles_far_interchange_and_respects_pause_stop_completed(db):
    now = datetime(2026, 12, 17, 12, 0, tzinfo=UTC)
    near_j = _create_journey(db, now=now, hours_ahead=1, name="Near Interchange")
    far_j = _create_journey(db, now=now, hours_ahead=24, name="Far Interchange")
    paused_j = _create_journey(db, now=now, hours_ahead=1, name="Paused Journey")
    completed_j = _create_journey(db, now=now, hours_ahead=-10, name="Completed Journey")

    activate_monitoring(db, near_j, now=now)
    activate_monitoring(db, far_j, now=now)
    activate_monitoring(db, paused_j, now=now)
    pause_monitoring(db, paused_j)
    completed_j.monitoring_state = MonitoringState.ACTIVE.value
    db.commit()

    # First cycle checks near_j and far_j, marks completed_j COMPLETED, skips paused_j.
    first = run_monitoring_cycle(db, now=now)
    assert first.checked == 2
    assert first.skipped_completed == 1
    assert str(near_j.id) in first.refreshed_journey_ids
    assert str(far_j.id) in first.refreshed_journey_ids

    # 20 minutes later (> 900s base interval, < 3600s far interval):
    # near_j is refreshed again; far_j is throttled by far-interchange interval.
    later = now + timedelta(minutes=20)
    second = run_monitoring_cycle(db, now=later)
    assert second.checked == 1
    assert second.refreshed_journey_ids == [str(near_j.id)]
    assert second.skipped_interval == 1

    stop_monitoring(db, near_j)
    third = run_monitoring_cycle(db, now=later + timedelta(minutes=20))
    assert str(near_j.id) not in third.refreshed_journey_ids
    for j in (near_j, far_j, paused_j, completed_j):
        db.delete(db.get(Journey, j.id))
    db.commit()


def test_scheduler_handles_provider_failure_and_recovers(db):
    now = datetime(2026, 12, 28, 12, 0, tzinfo=UTC)
    journey = _create_journey(db, now=now, hours_ahead=2, name="Recovery Journey")
    activate_monitoring(db, journey, now=now)

    # First cycle encounters an unhandled exception inside data_service -> recorded in last_error.
    class BrokenService:
        provider = None

    # Passing a non-provider raises AttributeError inside run_monitoring_cycle.
    class FailingDataService(TrainDataService):
        def __init__(self, session):
            self.db = session
            self.provider = None  # type: ignore[assignment]

        def status_for_leg(self, leg, *, now=None):
            raise RuntimeError("simulated provider crash")

    run_locked_monitoring_cycle(
        worker_id="worker-err",
        now=now,
        data_service=FailingDataService(db),
    )
    # Next cycle with a healthy RailRadar mocked provider succeeds and clears last_error.
    quota = RailRadarQuotaManager(monthly_limit=500, minute_limit=30)

    def handler(request: httpx.Request) -> httpx.Response:
        num = request.url.path.split("/")[3]
        if request.url.path.endswith("/live"):
            return httpx.Response(
                200,
                json={
                    "success": True,
                    "data": {
                        "trainNumber": num,
                        "status": "RUNNING",
                        "delayMinutes": 0,
                        "lastUpdatedAt": now.isoformat(),
                    },
                    "meta": {"traceId": "t-ok"},
                },
            )
        return httpx.Response(
            200,
            json={
                "success": True,
                "data": {
                    "train": {"number": num, "name": f"Train {num}"},
                    "route": [
                        {
                            "sequence": 1,
                            "station": {"code": "SBC", "name": "SBC"},
                            "departure": "06:00",
                            "departureDay": 1,
                        },
                        {
                            "sequence": 2,
                            "station": {"code": "MAS", "name": "MAS"},
                            "arrival": "09:00",
                            "arrivalDay": 1,
                        },
                    ],
                },
                "meta": {"traceId": "t-sched"},
            },
        )

    client = RailRadarClient(
        api_key="rr_mock_key",
        quota_manager=quota,
        transport=httpx.MockTransport(handler),
    )
    healthy_service = TrainDataService(
        db, provider=RailRadarProvider(db, client=client, quota_manager=quota)
    )
    ok_summary = run_locked_monitoring_cycle(
        worker_id="worker-ok",
        now=now + timedelta(minutes=20),
        data_service=healthy_service,
    )
    assert ok_summary.checked == 1
    # Re-running within live cache TTL reuses cached schedule and live responses.
    cached_summary = run_locked_monitoring_cycle(
        worker_id="worker-ok",
        now=now + timedelta(minutes=21),
        force=True,
        data_service=healthy_service,
    )
    assert cached_summary.checked == 1
    assert quota.snapshot(now=now)["monthly_used"] == 4
    db.delete(db.get(Journey, journey.id))
    db.query(TrainStatusSnapshot).filter(
        TrainStatusSnapshot.service_date == now.astimezone(IST).date()
    ).delete()
    db.commit()


def test_monitoring_status_endpoint_exposes_scheduler_diagnostics_without_secrets(api, db):
    res = api.get("/api/v1/monitoring/status")
    assert res.status_code == 200
    body = res.json()
    assert "scheduler" in body
    sched = body["scheduler"]
    for key in (
        "running",
        "cycle_interval_seconds",
        "last_cycle_started_at",
        "last_cycle_completed_at",
        "next_cycle_at",
        "eligible_journeys",
        "last_checked",
        "last_skipped",
        "stopped_quota",
        "last_error",
        "quota",
    ):
        assert key in sched
    assert "api_key" not in json.dumps(body).lower()
