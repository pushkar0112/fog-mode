"""Tests for live journey monitoring lifecycle, quota-aware scheduler, and notifications."""

from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import httpx

from app.core.constants import MonitoringState, NotificationType, RiskLevel
from app.db.seed import ensure_demo_user, upsert_stations, upsert_trains
from app.models import Journey, JourneyLeg, Notification
from app.services.monitor import refresh_journey
from app.services.monitoring_scheduler import (
    _INFLIGHT_JOURNEYS,
    activate_monitoring,
    pause_monitoring,
    run_monitoring_cycle,
    stop_monitoring,
)
from app.services.train_data.mock import MockTrainDataProvider
from app.services.train_data.quota import RailRadarQuotaManager
from app.services.train_data.railradar import RailRadarProvider
from app.services.train_data.railradar_client import RailRadarClient
from app.services.train_data.service import TrainDataService

IST = ZoneInfo("Asia/Kolkata")


def _create_test_journey(
    db, *, now: datetime, travel_offset_days: int = 1, name: str = "Monitored Route"
) -> Journey:
    user = ensure_demo_user(db)
    stations = upsert_stations(db)
    trains = {t.number: t for t in upsert_trains(db, stations)}
    t1 = trains["FM1001"]
    t2 = trains["FM2001"]

    dep1 = now + timedelta(days=travel_offset_days, hours=1)
    arr1 = dep1 + timedelta(hours=3)
    dep2 = arr1 + timedelta(minutes=90)
    arr2 = dep2 + timedelta(hours=3)

    journey = Journey(
        user_id=user.id,
        name=name,
        travel_date=(now + timedelta(days=travel_offset_days)).date(),
        status="active",
        monitoring_state=MonitoringState.NOT_MONITORED.value,
    )
    db.add(journey)
    db.flush()

    leg1 = JourneyLeg(
        journey_id=journey.id,
        train_id=t1.id,
        from_station_id=stations["SBC"].id,
        to_station_id=stations["MAS"].id,
        sequence=0,
        service_date=dep1.date(),
        scheduled_departure=dep1,
        scheduled_arrival=arr1,
    )
    leg2 = JourneyLeg(
        journey_id=journey.id,
        train_id=t2.id,
        from_station_id=stations["MAS"].id,
        to_station_id=stations["BZA"].id,
        sequence=1,
        service_date=dep2.date(),
        scheduled_departure=dep2,
        scheduled_arrival=arr2,
    )
    db.add_all([leg1, leg2])
    db.commit()
    db.refresh(journey)
    return journey


def _mock_railradar_provider(
    db, *, handler, monthly_limit: int = 500, poll_interval: int = 900
) -> tuple[TrainDataService, RailRadarQuotaManager]:
    quota = RailRadarQuotaManager(
        monthly_limit=monthly_limit,
        minute_limit=30,
        schedule_ttl_seconds=86400,
        live_ttl_seconds=poll_interval,
    )
    client = RailRadarClient(
        api_key="rr_mock_key",
        max_retries=0,
        quota_manager=quota,
        transport=httpx.MockTransport(handler),
    )
    provider = RailRadarProvider(db, client=client, quota_manager=quota, fallback_to_mock=False)
    return TrainDataService(db, provider=provider), quota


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


def _live_json(number: str, updated_at: datetime, delay: int) -> dict:
    return {
        "success": True,
        "data": {
            "trainNumber": number,
            "status": "DELAYED" if delay > 0 else "RUNNING",
            "delayMinutes": delay,
            "lastUpdatedAt": updated_at.isoformat(),
            "currentLocation": {"stationCode": "SBC"},
            "nextHalt": {"stationCode": "MAS"},
            "exceptions": [],
        },
        "meta": {"traceId": f"live-{number}-{delay}", "timestamp": updated_at.isoformat()},
    }


def test_monitoring_lifecycle_api_endpoints(client, db):
    now = datetime.now(IST)
    journey = _create_test_journey(db, now=now, travel_offset_days=2, name="Lifecycle API")
    assert journey.monitoring_state == MonitoringState.NOT_MONITORED.value

    res = client.post(f"/api/v1/journeys/{journey.id}/monitoring/activate")
    assert res.status_code == 200
    assert res.json()["monitoring_state"] == MonitoringState.ACTIVE.value

    res = client.post(f"/api/v1/journeys/{journey.id}/monitoring/pause")
    assert res.status_code == 200
    assert res.json()["monitoring_state"] == MonitoringState.PAUSED.value

    res = client.post(f"/api/v1/journeys/{journey.id}/monitoring/resume")
    assert res.status_code == 200
    assert res.json()["monitoring_state"] == MonitoringState.ACTIVE.value

    res = client.post(f"/api/v1/journeys/{journey.id}/monitoring/stop")
    assert res.status_code == 200
    assert res.json()["monitoring_state"] == MonitoringState.NOT_MONITORED.value

    status_res = client.get("/api/v1/monitoring/status")
    assert status_res.status_code == 200
    assert "counts" in status_res.json()


def test_scheduler_respects_states_completed_interval_and_inflight(db):
    now = datetime(2026, 12, 17, 12, 0, tzinfo=IST)
    not_monitored = _create_test_journey(db, now=now, travel_offset_days=1, name="Not Monitored")
    paused = _create_test_journey(db, now=now, travel_offset_days=1, name="Paused")
    activate_monitoring(db, paused, now=now)
    pause_monitoring(db, paused)

    completed = _create_test_journey(db, now=now, travel_offset_days=-2, name="Past Journey")
    completed.monitoring_state = MonitoringState.ACTIVE.value
    db.commit()

    active = _create_test_journey(db, now=now, travel_offset_days=1, name="Active Journey")
    activate_monitoring(db, active, now=now)

    # Mock mode run: only `active` should be checked; `completed` marked COMPLETED;
    # `not_monitored` and `paused` untouched.
    summary = run_monitoring_cycle(db, now=now, poll_interval_seconds=900)
    assert summary.checked == 1
    assert summary.skipped_completed == 1
    assert str(active.id) in summary.refreshed_journey_ids

    db.refresh(completed)
    db.refresh(not_monitored)
    db.refresh(paused)
    db.refresh(active)
    assert completed.monitoring_state == MonitoringState.COMPLETED.value
    assert not_monitored.monitoring_state == MonitoringState.NOT_MONITORED.value
    assert paused.monitoring_state == MonitoringState.PAUSED.value
    assert active.last_monitored_at is not None

    # Second run within poll interval skips `active`.
    summary2 = run_monitoring_cycle(db, now=now + timedelta(minutes=5), poll_interval_seconds=900)
    assert summary2.checked == 0
    assert summary2.skipped_interval == 1

    # In-flight guard prevents concurrent duplicate refresh of the same journey.
    _INFLIGHT_JOURNEYS.add(str(active.id))
    try:
        summary3 = run_monitoring_cycle(
            db, now=now + timedelta(minutes=20), force=True, poll_interval_seconds=900
        )
        assert summary3.skipped_inflight == 1
    finally:
        _INFLIGHT_JOURNEYS.discard(str(active.id))


def test_quota_exhaustion_stops_scheduler_and_cache_reused(db):
    now = datetime(2026, 12, 17, 12, 0, tzinfo=IST)
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        if request.url.path.endswith("/live"):
            num = request.url.path.split("/")[3]
            return httpx.Response(200, json=_live_json(num, now, delay=0))
        num = request.url.path.split("/")[3]
        return httpx.Response(200, json=_schedule_json(num, "SBC", "MAS"))

    j1 = _create_test_journey(db, now=now, travel_offset_days=1, name="Priority Near")
    j2 = _create_test_journey(db, now=now, travel_offset_days=3, name="Later Journey")
    activate_monitoring(db, j1, now=now)
    activate_monitoring(db, j2, now=now)

    # Monthly limit 4: enough for j1 (2 schedules + 2 live = 4 calls), then exhausted before j2.
    service, quota = _mock_railradar_provider(db, handler=handler, monthly_limit=4)
    summary = run_monitoring_cycle(db, now=now, data_service=service, user_id=j1.user_id)
    assert summary.checked == 1
    assert summary.refreshed_journey_ids == [str(j1.id)]
    assert summary.stopped_quota is True
    assert len(calls) == 4
    assert quota.snapshot(now=now)["monthly_exhausted"] is True


def test_risk_and_notification_transitions_delay_escalation_recovery_reentry_and_stale(db):
    now = datetime(2026, 12, 17, 12, 0, tzinfo=IST)
    journey = _create_test_journey(db, now=now, travel_offset_days=10, name="Transitions")
    activate_monitoring(db, journey, now=now)

    current_delay = {"FM1001": 0, "FM2001": 0}
    updated_at = {"ts": now}
    fail_upstream = {"flag": False}

    def handler(request: httpx.Request) -> httpx.Response:
        if fail_upstream["flag"]:
            return httpx.Response(503, text="down")
        parts = request.url.path.split("/")
        num = parts[3]
        if request.url.path.endswith("/live"):
            return httpx.Response(200, json=_live_json(num, updated_at["ts"], current_delay[num]))
        return httpx.Response(200, json=_schedule_json(num, "SBC", "MAS"))

    service, _ = _mock_railradar_provider(db, handler=handler, poll_interval=1)

    # This simulated lifecycle needs simulated walking times alongside the mock train feed.
    # Production RailRadar must not infer a real transfer from a fictional station.
    service.provider.get_transfer_estimate = MockTrainDataProvider(db).get_transfer_estimate

    # 1. Baseline SAFE (0 min delay)
    r1 = refresh_journey(db, journey, now=now, data_service=service)
    assert r1.analyses[0].risk_level == RiskLevel.SAFE.value
    assert journey.monitoring_state == MonitoringState.ACTIVE.value

    # 2. Delay increases to 45m -> CAUTION + delay notification + escalation notification
    t2 = now + timedelta(seconds=10)
    current_delay["FM1001"] = 45
    updated_at["ts"] = t2
    r2 = refresh_journey(db, journey, now=t2, data_service=service)
    assert r2.analyses[0].risk_level == RiskLevel.CAUTION.value
    types2 = {n.type for n in r2.notifications}
    assert NotificationType.DELAY.value in types2
    assert NotificationType.RISK_CHANGE.value in types2

    # 3. Escalate to 60m -> HIGH_RISK + DISRUPTED monitoring state
    t3 = t2 + timedelta(seconds=10)
    current_delay["FM1001"] = 60
    updated_at["ts"] = t3
    r3 = refresh_journey(db, journey, now=t3, data_service=service)
    assert r3.analyses[0].risk_level == RiskLevel.HIGH_RISK.value
    assert journey.monitoring_state == MonitoringState.DISRUPTED.value

    # 4. Recover to 0m -> SAFE + recovery notification + ACTIVE monitoring state
    t4 = t3 + timedelta(seconds=10)
    current_delay["FM1001"] = 0
    updated_at["ts"] = t4
    r4 = refresh_journey(db, journey, now=t4, data_service=service)
    assert r4.analyses[0].risk_level == RiskLevel.SAFE.value
    assert journey.monitoring_state == MonitoringState.ACTIVE.value
    assert any(
        n.type == NotificationType.RISK_CHANGE.value and n.payload.get("recovery") is True
        for n in r4.notifications
    )

    # 5. Re-enter CAUTION (45m) -> new CAUTION notification emitted
    t5 = t4 + timedelta(seconds=10)
    current_delay["FM1001"] = 45
    updated_at["ts"] = t5
    r5 = refresh_journey(db, journey, now=t5, data_service=service)
    assert r5.analyses[0].risk_level == RiskLevel.CAUTION.value
    assert any(n.type == NotificationType.RISK_CHANGE.value for n in r5.notifications)

    # 6. Provider fails and retained observation becomes stale -> UNKNOWN + STALE_DATA
    fail_upstream["flag"] = True
    t6 = t5 + timedelta(minutes=30)
    r6 = refresh_journey(db, journey, now=t6, data_service=service)
    assert r6.analyses[0].risk_level == RiskLevel.UNKNOWN.value
    assert any(n.type == NotificationType.STALE_DATA.value for n in r6.notifications)

    stop_monitoring(db, journey)
    assert journey.monitoring_state == MonitoringState.NOT_MONITORED.value
    assert db.query(Notification).filter(Notification.journey_id == journey.id).count() >= 5
