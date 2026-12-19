"""Phase 9 reliability, observability, and notification isolation regressions."""

from __future__ import annotations

import concurrent.futures
import threading
import time
import uuid
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import httpx
from fastapi import Response
from sqlalchemy import delete, select

from app.core.config import settings
from app.core.constants import MonitoringState, NotificationType, RiskLevel
from app.db.seed import ensure_demo_user, upsert_stations, upsert_trains
from app.db.session import SessionLocal
from app.main import readiness
from app.models import (
    ConnectionAnalysis,
    Journey,
    JourneyLeg,
    MonitoringSchedulerState,
    Notification,
    User,
)
from app.services.monitoring_scheduler import (
    activate_monitoring,
    pause_monitoring,
    run_locked_monitoring_cycle,
    run_monitoring_cycle,
)
from app.services.notifications.service import NotificationService
from app.services.risk_engine.engine import evaluate_connection
from app.services.risk_engine.types import ConnectionRiskContext, RiskThresholds
from app.services.train_data.quota import RailRadarQuotaManager
from app.services.train_data.railradar import (
    RailRadarProvider,
    reset_shared_quota_manager,
)
from app.services.train_data.railradar_client import RailRadarClient
from app.services.train_data.service import TrainDataService

IST = ZoneInfo("Asia/Kolkata")


def _schedule_json(number: str, from_code: str, to_code: str) -> dict:
    return {
        "success": True,
        "data": {
            "train": {
                "number": number,
                "name": f"Train {number}",
                "source": {"code": from_code, "name": from_code},
                "destination": {"code": to_code, "name": to_code},
            },
            "route": [
                {
                    "sequence": 1,
                    "station": {"code": from_code, "name": from_code},
                    "arrival": None,
                    "departure": "06:00",
                    "arrivalDay": 1,
                    "departureDay": 1,
                    "platform": "1",
                },
                {
                    "sequence": 2,
                    "station": {"code": to_code, "name": to_code},
                    "arrival": "09:00",
                    "departure": None,
                    "arrivalDay": 1,
                    "departureDay": 1,
                    "platform": "2",
                },
            ],
        },
        "meta": {"traceId": f"sched-{number}"},
    }


def _live_json(number: str, updated_at: datetime, delay: int = 0) -> dict:
    return {
        "success": True,
        "data": {
            "trainNumber": number,
            "status": "DELAYED" if delay > 0 else "RUNNING",
            "delayMinutes": delay,
            "lastUpdatedAt": updated_at.isoformat(),
            "currentLocation": {"stationCode": "SBC", "stationName": "KSR Bengaluru"},
            "nextHalt": {"stationCode": "MAS", "stationName": "MGR Chennai Central"},
            "exceptions": [],
        },
        "meta": {"traceId": f"live-{number}-{delay}"},
    }


def _make_user(db, label: str) -> User:
    user = User(
        email=f"phase9-{label}-{uuid.uuid4().hex[:8]}@example.com",
        full_name=f"Phase 9 {label}",
        password_hash="not-used",
        is_demo=False,
    )
    db.add(user)
    db.flush()
    return user


def _make_journey(
    db,
    user: User,
    *,
    now: datetime,
    name: str,
    hours_ahead: float = 2,
    monitoring_state: str = MonitoringState.NOT_MONITORED.value,
) -> Journey:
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
        monitoring_state=monitoring_state,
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


def test_observability_exposes_quota_cache_metrics_and_no_secret(api, db, monkeypatch):
    now = datetime(2026, 12, 17, 12, 0, tzinfo=UTC)
    service_date = date(2026, 12, 17)
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        num = request.url.path.split("/")[3]
        if request.url.path.endswith("/live"):
            return httpx.Response(200, json=_live_json(num, now))
        return httpx.Response(200, json=_schedule_json(num, "MMCT", "NDLS"))

    quota = RailRadarQuotaManager(monthly_limit=500, minute_limit=30)
    client = RailRadarClient(
        api_key="rr_phase9_secret_token",
        max_retries=0,
        quota_manager=quota,
        transport=httpx.MockTransport(handler),
    )
    provider = RailRadarProvider(db, client=client, quota_manager=quota)

    assert provider.get_timetable("12951", service_date) is not None
    assert provider.get_running_status("12951", service_date, now=now) is not None
    first = quota.snapshot(now=now)
    assert first["monthly_used"] == 2
    assert first["schedule_requests"] == 1
    assert first["live_requests"] == 1
    assert first["cache_hits"] == 0
    assert first["cache_misses"] == 2
    assert first["last_successful_provider_update_at"] is not None
    assert first["last_cache_update_at"] is not None
    assert len(calls) == 2

    assert provider.get_timetable("12951", service_date) is not None
    assert provider.get_running_status("12951", service_date, now=now) is not None
    second = quota.snapshot(now=now)
    assert second["cache_hits"] == 2
    assert second["cache_misses"] == 2
    assert second["cache_hit_rate"] == 0.5
    assert len(calls) == 2

    # A fresh worker reads the shared PostgreSQL cache without provider calls.
    fresh_quota = RailRadarQuotaManager(monthly_limit=500, minute_limit=30)
    fresh_client = RailRadarClient(
        api_key="rr_phase9_secret_token",
        max_retries=0,
        quota_manager=fresh_quota,
        transport=httpx.MockTransport(lambda req: httpx.Response(503, text="unexpected")),
    )
    fresh_provider = RailRadarProvider(db, client=fresh_client, quota_manager=fresh_quota)
    assert fresh_provider.get_timetable("12951", service_date) is not None
    assert fresh_provider.get_running_status("12951", service_date, now=now) is not None
    fresh_snap = fresh_quota.snapshot(now=now)
    assert fresh_snap["cache_shared_hits"] == 2
    assert fresh_snap["monthly_used"] == 2
    assert len(calls) == 2

    monkeypatch.setattr(settings, "train_data_provider", "railradar")
    monkeypatch.setattr(settings, "railradar_api_key", "rr_phase9_secret_token")
    reset_shared_quota_manager()
    try:
        res = api.get("/api/v1/monitoring/status")
        assert res.status_code == 200
        body = res.json()
        sched = body["scheduler"]
        quota_body = sched["quota"]
        for key in (
            "monthly_used",
            "monthly_remaining",
            "minute_remaining",
            "schedule_requests",
            "live_requests",
            "cache_hits",
            "cache_misses",
            "last_successful_provider_update_at",
            "last_cache_update_at",
            "eligible_journeys",
            "last_checked",
            "last_skipped",
            "last_error",
        ):
            assert key in quota_body or key in sched
        assert "rr_phase9_secret_token" not in res.text
        assert body["provider"]["last_data_at"] is not None
        assert quota_body["last_successful_provider_update_at"] is not None
    finally:
        reset_shared_quota_manager()


def test_readiness_and_health_degrade_when_dependencies_fail(monkeypatch):
    class BrokenSession:
        def __enter__(self):
            raise RuntimeError("database down")

        def __exit__(self, exc_type, exc, tb):
            return False

    monkeypatch.setattr("app.main.SessionLocal", lambda: BrokenSession())
    response = Response()
    body = readiness(response)
    assert response.status_code == 503
    assert body == {"status": "not_ready", "database": "unavailable"}

    class BrokenDb:
        def execute(self, *args, **kwargs):
            raise RuntimeError("database down")

        def rollback(self):
            return None

    class BrokenTrainDataService:
        def __init__(self, db):
            self.db = db

        def provider_health(self):
            raise RuntimeError("provider health unavailable")

    monkeypatch.setattr("app.api.v1.health.TrainDataService", BrokenTrainDataService)
    from app.api.v1.health import health

    health_body = health(BrokenDb())
    assert health_body["status"] == "degraded"
    assert health_body["database"] == "unavailable"
    assert health_body["train_data_provider"] == "unavailable"
    assert health_body["train_data_mode"] == "unavailable"


def test_lost_lease_stops_cycle_and_owner_state_is_not_overwritten(db):
    now = datetime(2026, 12, 17, 12, 0, tzinfo=UTC)
    user = ensure_demo_user(db)
    journey = _make_journey(db, user, now=now, name="Lease Loss Journey")
    activate_monitoring(db, journey, now=now)
    try:
        owner_switched = {"done": False}

        def stop_after_losing_lease() -> bool:
            if not owner_switched["done"]:
                owner_switched["done"] = True
                with SessionLocal() as other:
                    row = other.get(MonitoringSchedulerState, "default")
                    assert row is not None
                    row.worker_id = "worker-b"
                    row.lease_expires_at = now + timedelta(seconds=120)
                    other.commit()
            return False

        summary = run_locked_monitoring_cycle(
            worker_id="worker-a",
            now=now,
            should_stop=stop_after_losing_lease,
            force=True,
        )
        assert summary.lease_lost is True
        assert summary.checked == 0
        assert summary.skipped_locked is False

        db.expire_all()
        row = db.get(MonitoringSchedulerState, "default")
        assert row is not None
        assert row.worker_id == "worker-b"
        assert row.last_cycle_completed_at is None
        assert row.last_checked_count == 0
    finally:
        db.delete(db.get(Journey, journey.id))
        db.commit()


def test_concurrent_workers_share_lease_cache_and_quota_without_duplicate_polling(db):
    now = datetime(2026, 12, 17, 12, 0, tzinfo=UTC)
    user = _make_user(db, "workers")
    journeys = [
        _make_journey(
            db,
            user,
            now=now,
            name="Worker Near",
            hours_ahead=0.5,
            monitoring_state=MonitoringState.ACTIVE.value,
        ),
        _make_journey(
            db,
            user,
            now=now,
            name="Worker Disrupted",
            hours_ahead=2,
            monitoring_state=MonitoringState.DISRUPTED.value,
        ),
    ]
    paused = _make_journey(
        db,
        user,
        now=now,
        name="Worker Paused",
        hours_ahead=1,
        monitoring_state=MonitoringState.ACTIVE.value,
    )
    pause_monitoring(db, paused)
    completed = _make_journey(db, user, now=now, name="Worker Completed", hours_ahead=-10)
    completed.monitoring_state = MonitoringState.ACTIVE.value
    db.commit()

    calls: list[str] = []
    calls_lock = threading.Lock()

    def handler(request: httpx.Request) -> httpx.Response:
        with calls_lock:
            calls.append(request.url.path)
        time.sleep(0.25)
        if request.url.path.endswith("/live"):
            num = request.url.path.split("/")[3]
            return httpx.Response(200, json=_live_json(num, now, delay=0))
        route = {
            "FM1001": ("SBC", "MAS"),
            "FM2001": ("MAS", "BZA"),
        }
        num = request.url.path.split("/")[3]
        from_code, to_code = route.get(num, ("SBC", "MAS"))
        return httpx.Response(200, json=_schedule_json(num, from_code, to_code))

    barrier = threading.Barrier(4)

    def run_worker(idx: int):
        quota = RailRadarQuotaManager(monthly_limit=500, minute_limit=30)
        client = RailRadarClient(
            api_key="rr_phase9_worker_key",
            max_retries=0,
            quota_manager=quota,
            transport=httpx.MockTransport(handler),
        )
        with SessionLocal() as worker_db:
            provider = RailRadarProvider(
                worker_db, client=client, quota_manager=quota, fallback_to_mock=False
            )
            service = TrainDataService(worker_db, provider=provider)
            barrier.wait()
            summary = run_locked_monitoring_cycle(
                worker_id=f"worker-{idx}",
                now=now,
                force=True,
                user_id=user.id,
                data_service=service,
            )
            return summary, quota.snapshot(now=now)

    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            outcomes = list(pool.map(run_worker, range(4)))
        winners = [item for item in outcomes if not item[0].skipped_locked]
        skipped = [item for item in outcomes if item[0].skipped_locked]
        assert len(winners) == 1
        assert len(skipped) == 3
        winner, winner_quota = winners[0]
        # Two eligible active/disrupted journeys; paused excluded and completed skipped.
        assert winner.eligible == 3
        assert winner.checked == 2
        assert winner.skipped_completed == 1
        assert winner.stopped_quota is False
        assert winner.errors == 0
        assert sorted(winner.refreshed_journey_ids) == sorted(str(j.id) for j in journeys)
        # Shared schedule/live cache means exactly four upstream calls for two journeys.
        assert len(calls) == 4
        assert sum(1 for path in calls if path.endswith("/live")) == 2
        assert winner_quota["monthly_used"] == 4
        assert winner_quota["schedule_requests"] == 2
        assert winner_quota["live_requests"] == 2
        assert winner_quota["cache_misses"] == 4
        assert winner_quota["cache_hits"] == 4

        db.expire_all()
        assert db.get(Journey, paused.id).monitoring_state == MonitoringState.PAUSED.value
        assert db.get(Journey, completed.id).monitoring_state == MonitoringState.COMPLETED.value
    finally:
        for journey in [*journeys, paused, completed]:
            with SessionLocal() as cleanup:
                row = cleanup.get(Journey, journey.id)
                if row is not None:
                    cleanup.delete(row)
                    cleanup.commit()
        with SessionLocal() as cleanup:
            row = cleanup.get(User, user.id)
            if row is not None:
                cleanup.delete(row)
                cleanup.commit()


def test_multi_passenger_notifications_are_isolated_and_deduplicated(db):
    now = datetime(2026, 12, 17, 12, 0, tzinfo=UTC)
    user_a = _make_user(db, "a")
    user_b = _make_user(db, "b")
    journey_a = _make_journey(db, user_a, now=now, name="Passenger A Route")
    journey_b = _make_journey(db, user_b, now=now, name="Passenger B Route")
    activate_monitoring(db, journey_a, now=now)
    activate_monitoring(db, journey_b, now=now)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/live"):
            num = request.url.path.split("/")[3]
            return httpx.Response(200, json=_live_json(num, now, delay=45))
        num = request.url.path.split("/")[3]
        route = {"FM1001": ("SBC", "MAS"), "FM2001": ("MAS", "BZA")}
        from_code, to_code = route.get(num, ("SBC", "MAS"))
        return httpx.Response(200, json=_schedule_json(num, from_code, to_code))

    quota = RailRadarQuotaManager(monthly_limit=500, minute_limit=30, live_ttl_seconds=1)
    client = RailRadarClient(
        api_key="rr_phase9_notify_key",
        max_retries=0,
        quota_manager=quota,
        transport=httpx.MockTransport(handler),
    )
    provider = RailRadarProvider(db, client=client, quota_manager=quota, fallback_to_mock=False)
    service = TrainDataService(db, provider=provider)

    # Keep other tests' leftover monitored journeys out of this global cycle.
    other_journeys = db.scalars(
        select(Journey).where(
            Journey.monitoring_state.in_(
                [MonitoringState.ACTIVE.value, MonitoringState.DISRUPTED.value]
            ),
            Journey.id.notin_([journey_a.id, journey_b.id]),
        )
    ).all()
    saved_states = [(item.id, item.monitoring_state) for item in other_journeys]
    for item in other_journeys:
        item.monitoring_state = MonitoringState.PAUSED.value
    db.commit()

    try:
        first = run_monitoring_cycle(db, now=now, force=True, data_service=service)
        assert first.checked == 2
        rows = db.scalars(
            select(Notification).where(
                Notification.journey_id.in_([journey_a.id, journey_b.id])
            )
        ).all()
        by_user: dict[uuid.UUID, set[uuid.UUID]] = {}
        for notification in rows:
            by_user.setdefault(notification.user_id, set()).add(notification.journey_id)
        assert by_user[user_a.id] == {journey_a.id}
        assert by_user[user_b.id] == {journey_b.id}
        assert all(notification.journey_id in {journey_a.id, journey_b.id} for notification in rows)
        count_after_first = len(rows)
        assert count_after_first >= 4

        # Same observation/delay and unchanged risk state do not create duplicates.
        second = run_monitoring_cycle(
            db, now=now + timedelta(seconds=5), force=True, data_service=service
        )
        assert second.checked == 2
        rows_after = db.scalars(
            select(Notification).where(
                Notification.journey_id.in_([journey_a.id, journey_b.id])
            )
        ).all()
        assert len(rows_after) == count_after_first
    finally:
        for user in (user_a, user_b):
            with SessionLocal() as cleanup:
                row = cleanup.get(User, user.id)
                if row is not None:
                    cleanup.delete(row)
                    cleanup.commit()
        for journey_id, state in saved_states:
            with SessionLocal() as cleanup:
                row = cleanup.get(Journey, journey_id)
                if row is not None:
                    row.monitoring_state = state
                    cleanup.commit()


def test_missing_live_status_is_unavailable_and_mixed_reason_not_simulated(db):
    user = ensure_demo_user(db)
    journey = db.scalar(
        select(Journey).where(Journey.user_id == user.id, Journey.name.ilike("%Scenario C%"))
    )
    assert journey is not None
    leg = sorted(journey.legs, key=lambda item: item.sequence)[0]
    quota = RailRadarQuotaManager(monthly_limit=500, minute_limit=30)
    client = RailRadarClient(
        api_key="rr_phase9_unavailable_key",
        max_retries=0,
        quota_manager=quota,
        transport=httpx.MockTransport(lambda req: httpx.Response(503, text="unavailable")),
    )
    provider = RailRadarProvider(db, client=client, quota_manager=quota, fallback_to_mock=False)
    runtime = TrainDataService(db, provider=provider).status_for_leg(
        leg, now=datetime(2026, 12, 17, 12, 0, tzinfo=UTC)
    )
    assert runtime.status is None
    assert runtime.data_source == "unavailable"
    assert runtime.status_label == "unknown"
    assert runtime.is_live is False

    now = datetime(2027, 1, 10, 8, 0, tzinfo=UTC)
    context = ConnectionRiskContext(
        first_train_number="12951",
        connecting_train_number="12952",
        interchange_station_code="NDLS",
        interchange_station_name="New Delhi",
        first_train_scheduled_arrival=now,
        first_train_estimated_arrival=now,
        connecting_scheduled_departure=now + timedelta(hours=4),
        boarding_cutoff_minutes=10,
        platform_transfer_minutes=12.0,
        transfer_source="platform_matrix",
        safety_buffer_minutes=8.0,
        from_platform="1",
        to_platform="2",
        data_captured_at=now,
        data_source="mixed",
        is_live=False,
        provider_confidence=0.88,
        now=now,
    )
    assessment = evaluate_connection(context, RiskThresholds())
    assert assessment.risk_level == RiskLevel.SAFE
    assert "mixed sources; not all legs are live" in assessment.reasons[-1]
    assert "simulated demo data" not in assessment.reasons[-1]


def test_alternative_alert_is_persisted_once_for_a_recommendation(db):
    user = db.scalar(select(User))
    journey = db.scalar(
        select(Journey).where(Journey.user_id == user.id, Journey.name.ilike("%Scenario C%"))
    )
    assert user is not None and journey is not None
    analysis = db.scalar(
        select(ConnectionAnalysis)
        .where(ConnectionAnalysis.journey_id == journey.id)
        .order_by(ConnectionAnalysis.created_at.desc())
    )
    assert analysis is not None
    assert analysis.risk_level == RiskLevel.HIGH_RISK.value
    alt_key = (
        f"alternative:{journey.id}:{analysis.from_leg_id}:{analysis.to_leg_id}:"
        f"ZZ9999:{date(2027, 1, 10).isoformat()}"
    )
    db.execute(delete(Notification).where(Notification.dedupe_key == alt_key))
    db.commit()
    feasible = SimpleNamespace(
        timetable=SimpleNamespace(
            train_number="ZZ9999",
            train_name="Unique Recovery Express",
            service_date=date(2027, 1, 10),
        ),
        estimated_departure=datetime(2027, 1, 10, 14, 15, tzinfo=IST),
        scheduled_departure=datetime(2027, 1, 10, 14, 15, tzinfo=IST),
        transfer_buffer_minutes=42.0,
        is_live=False,
    )
    service = NotificationService(db)
    try:
        created = service.notify_risk_changes(
            user, journey, {}, [analysis], {analysis.id: [feasible]}
        )
        alternatives = [n for n in created if n.type == NotificationType.ALTERNATIVE.value]
        assert len(alternatives) == 1
        assert alternatives[0].dedupe_key == alt_key
        assert "ZZ9999" in alternatives[0].title
        again = service.notify_risk_changes(
            user, journey, {}, [analysis], {analysis.id: [feasible]}
        )
        assert not [n for n in again if n.type == NotificationType.ALTERNATIVE.value]
    finally:
        db.execute(delete(Notification).where(Notification.dedupe_key == alt_key))
        db.commit()
