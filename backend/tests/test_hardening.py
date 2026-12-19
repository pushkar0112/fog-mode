"""Phase 5 hardening tests: shared DB caching, scheduler resilience, and security."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import httpx

from app.core.config import settings
from app.core.constants import MonitoringState
from app.db.seed import ensure_demo_user, upsert_stations, upsert_trains
from app.models import Journey, JourneyLeg, MonitoringSchedulerState
from app.services.monitoring_scheduler import (
    activate_monitoring,
    run_locked_monitoring_cycle,
    run_monitoring_cycle,
)
from app.services.train_data.quota import RailRadarQuotaManager
from app.services.train_data.railradar import RailRadarProvider
from app.services.train_data.railradar_client import RailRadarClient

IST = ZoneInfo("Asia/Kolkata")


def test_shared_postgresql_cache_across_workers_preserves_timestamps(db):
    now = datetime(2026, 12, 17, 12, 0, tzinfo=IST)
    source_ts = now - timedelta(minutes=3)
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if request.url.path.endswith("/live"):
            return httpx.Response(
                200,
                json={
                    "success": True,
                    "data": {
                        "trainNumber": "12951",
                        "status": "DELAYED",
                        "delayMinutes": 10,
                        "lastUpdatedAt": source_ts.isoformat(),
                    },
                    "meta": {"traceId": "t-shared-1"},
                },
            )
        return httpx.Response(
            200,
            json={
                "success": True,
                "data": {
                    "train": {"number": "12951", "name": "Tejas Rajdhani"},
                    "route": [
                        {
                            "sequence": 1,
                            "station": {"code": "MMCT", "name": "Mumbai Central"},
                            "departure": "17:00",
                            "departureDay": 1,
                        },
                        {
                            "sequence": 2,
                            "station": {"code": "NDLS", "name": "New Delhi"},
                            "arrival": "08:32",
                            "arrivalDay": 2,
                        },
                    ],
                },
                "meta": {"traceId": "t-shared-sched"},
            },
        )

    # Worker A populates cache in PostgreSQL.
    quota_a = RailRadarQuotaManager(monthly_limit=500, minute_limit=30, live_ttl_seconds=900)
    client_a = RailRadarClient(
        api_key="rr_worker_a_secret",
        quota_manager=quota_a,
        transport=httpx.MockTransport(handler),
    )
    provider_a = RailRadarProvider(db, client=client_a, quota_manager=quota_a)
    assert provider_a.get_timetable("12951", date(2026, 12, 17)) is not None
    status_a = provider_a.get_running_status("12951", date(2026, 12, 17), now=now)
    assert status_a is not None
    assert calls == 2

    # Worker B has empty in-memory cache and failing transport: reads from shared PostgreSQL cache!
    quota_b = RailRadarQuotaManager(monthly_limit=500, minute_limit=30, live_ttl_seconds=900)
    client_b = RailRadarClient(
        api_key="rr_worker_b_secret",
        max_retries=0,
        quota_manager=quota_b,
        transport=httpx.MockTransport(lambda req: httpx.Response(503, text="should not be called")),
    )
    provider_b = RailRadarProvider(db, client=client_b, quota_manager=quota_b)
    tt_b = provider_b.get_timetable("12951", date(2026, 12, 17))
    status_b = provider_b.get_running_status("12951", date(2026, 12, 17), now=now)
    assert tt_b is not None and tt_b.train_number == "12951"
    assert status_b is not None
    assert status_b.source_updated_at == source_ts
    assert status_b.is_stale(now) is False
    # Later, shared cached observation still becomes stale relative to source_updated_at.
    assert status_b.is_stale(now + timedelta(minutes=30)) is True
    assert calls == 2


def test_graceful_shutdown_stops_active_cycle_between_journeys(db):
    now = datetime(2026, 12, 29, 12, 0, tzinfo=UTC)
    user = ensure_demo_user(db)
    stations = upsert_stations(db)
    trains = {t.number: t for t in upsert_trains(db, stations)}

    created: list[Journey] = []
    for idx in range(2):
        dep1 = now + timedelta(hours=2 + idx)
        arr1 = dep1 + timedelta(hours=2)
        j = Journey(
            user_id=user.id,
            name=f"Shutdown Test {idx}",
            travel_date=dep1.date(),
            status="active",
            monitoring_state=MonitoringState.NOT_MONITORED.value,
        )
        db.add(j)
        db.flush()
        db.add(
            JourneyLeg(
                journey_id=j.id,
                train_id=trains["FM1001"].id,
                from_station_id=stations["SBC"].id,
                to_station_id=stations["MAS"].id,
                sequence=0,
                service_date=dep1.date(),
                scheduled_departure=dep1,
                scheduled_arrival=arr1,
            )
        )
        db.commit()
        db.refresh(j)
        activate_monitoring(db, j, now=now)
        created.append(j)

    try:
        # Stop immediately before processing any journey.
        summary = run_monitoring_cycle(db, now=now, should_stop=lambda: True)
        assert summary.checked == 0

        # Lease renewal updates lease_expires_at during locked cycle.
        locked_summary = run_locked_monitoring_cycle(
            worker_id="worker-renew", lease_seconds=60, now=now
        )
        assert locked_summary.checked >= 2
        row = db.get(MonitoringSchedulerState, "default")
        assert row is not None and row.lease_expires_at is None
    finally:
        for j in created:
            db.delete(db.get(Journey, j.id))
        db.commit()


def test_security_production_force_monitoring_blocked_and_no_secret_leak(
    api, db, monkeypatch
):
    from app.core.security import create_access_token
    from app.services.journeys import ensure_demo_user

    demo_user = ensure_demo_user(db)
    monkeypatch.setattr(settings, "railradar_api_key", "rr_super_secret_prod_token")
    monkeypatch.setattr(settings, "auth_secret_key", "test-production-jwt-secret-key-32bytes")
    monkeypatch.setattr(settings, "app_env", "production")

    # Unauthenticated request in production must fail with 401 (no demo user fallback).
    unauth = api.post("/api/v1/monitoring/run?force=true")
    assert unauth.status_code == 401

    token = create_access_token(user_id=str(demo_user.id), role=demo_user.role)
    headers = {"Authorization": f"Bearer {token}"}
    res = api.post("/api/v1/monitoring/run?force=true", headers=headers)
    assert res.status_code == 403
    assert res.json()["error"]["code"] == "force_monitoring_disabled"

    # Diagnostics & search endpoints never leak secrets and safely parameterize queries.
    status_res = api.get("/api/v1/monitoring/status", headers=headers)
    assert status_res.status_code == 200
    assert "rr_super_secret_prod_token" not in json.dumps(status_res.json())

    health_res = api.get("/api/v1/health/provider")
    assert health_res.status_code == 200
    assert "rr_super_secret_prod_token" not in json.dumps(health_res.json())

    sqli_stations = api.get("/api/v1/stations/search?q=' OR '1'='1", headers=headers)
    assert sqli_stations.status_code == 200
    sqli_trains = api.get("/api/v1/trains?q='; DROP TABLE trains;--", headers=headers)
    assert sqli_trains.status_code == 200
