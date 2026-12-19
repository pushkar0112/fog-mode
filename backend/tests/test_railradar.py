"""Automated tests for RailRadar client, quota manager, and provider (mocked HTTP only)."""

from __future__ import annotations

import concurrent.futures
import json
import time
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import httpx
import pytest
from sqlalchemy import select

from app.core.config import settings
from app.core.constants import DataSource, RiskLevel, TrainStatus
from app.services.risk_engine.engine import evaluate_connection
from app.services.risk_engine.types import ConnectionRiskContext
from app.services.train_data.mock import MockTrainDataProvider
from app.services.train_data.quota import QuotaExhaustedError, RailRadarQuotaManager
from app.services.train_data.railradar import (
    RailRadarProvider,
    reset_shared_quota_manager,
)
from app.services.train_data.railradar_client import (
    RailRadarAuthError,
    RailRadarClient,
    RailRadarConfigError,
    RailRadarNotFoundError,
    RailRadarRateLimitError,
    RailRadarResponseError,
    RailRadarTimeoutError,
    RailRadarUpstreamError,
    RailRadarValidationError,
    run_sync,
)
from app.services.train_data.service import build_provider

IST = ZoneInfo("Asia/Kolkata")


def _sample_schedule_payload() -> dict:
    return {
        "success": True,
        "data": {
            "train": {
                "number": "12919",
                "name": "Malwa SF Express",
                "source": {"code": "INDB", "name": "Indore Junction"},
                "destination": {"code": "SVDK", "name": "Shri Mata Vaishno Devi Katra"},
            },
            "route": [
                {
                    "sequence": 1,
                    "station": {"code": "INDB", "name": "Indore Junction"},
                    "arrival": None,
                    "departure": "23:55",
                    "arrivalDay": 1,
                    "departureDay": 1,
                    "platform": "1",
                    "isHalt": True,
                    "distanceKm": 0,
                },
                {
                    "sequence": 2,
                    "station": {"code": "UJN", "name": "Ujjain Junction"},
                    "arrival": "00:55",
                    "departure": "01:00",
                    "arrivalDay": 2,
                    "departureDay": 2,
                    "platform": None,
                    "isHalt": True,
                    "distanceKm": 79,
                },
                {
                    "sequence": 3,
                    "station": {"code": "NDLS", "name": "New Delhi"},
                    "arrival": "14:20",
                    "departure": None,
                    "arrivalDay": 2,
                    "departureDay": 2,
                    "platform": "4",
                    "isHalt": True,
                    "distanceKm": 850,
                },
            ],
        },
        "meta": {"traceId": "trace-sched-1"},
    }


def _sample_live_payload(updated_at: datetime, delay: int = 25) -> dict:
    return {
        "success": True,
        "data": {
            "trainNumber": "12919",
            "trainName": "Malwa SF Express",
            "journeyDate": "2026-12-17",
            "status": "DELAYED" if delay > 0 else "RUNNING",
            "runningDelayMinutes": delay,
            "currentLocation": {
                "updatedAt": updated_at.isoformat(),
            },
            "lastHalt": {"code": "INDB", "name": "Indore Junction"},
            "nextHalt": {
                "code": "UJN",
                "name": "Ujjain Junction",
                "expectedArrival": "2026-12-18T01:20:00+05:30",
                "platform": "3",
            },
            "exceptions": [],
            "route": [
                {
                    "code": "UJN",
                    "platform": "3",
                    "expectedArrival": "2026-12-18T01:20:00+05:30",
                }
            ],
        },
        "meta": {
            "traceId": "trace-live-1",
            "timestamp": updated_at.isoformat(),
        },
    }


def test_provider_selection_and_missing_key_error(db, monkeypatch):
    reset_shared_quota_manager()
    monkeypatch.setattr(settings, "train_data_provider", "mock")
    assert isinstance(build_provider(db), MockTrainDataProvider)

    monkeypatch.setattr(settings, "train_data_provider", "railradar")
    monkeypatch.setattr(settings, "railradar_api_key", None)
    monkeypatch.setattr(settings, "train_data_api_key", None)
    with pytest.raises(RailRadarConfigError, match="RAILRADAR_API_KEY"):
        build_provider(db)

    monkeypatch.setattr(settings, "railradar_api_key", "rr_test_secret_key")
    provider = build_provider(db)
    assert isinstance(provider, RailRadarProvider)
    assert provider.is_live is True
    assert provider.data_source == DataSource.RAILRADAR.value


def test_schedule_normalization_and_day_offsets(db):
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        assert request.headers["Authorization"] == "Bearer rr_test_key"
        return httpx.Response(200, json=_sample_schedule_payload())

    quota = RailRadarQuotaManager()
    client = RailRadarClient(
        api_key="rr_test_key",
        quota_manager=quota,
        transport=httpx.MockTransport(handler),
    )
    provider = RailRadarProvider(db, client=client, quota_manager=quota)

    service_date = date(2026, 12, 17)
    tt = provider.get_timetable("12919", service_date)
    assert tt is not None
    assert tt.train_number == "12919"
    assert tt.source_code == "INDB"
    assert tt.destination_code == "SVDK"
    assert tt.is_live is True
    assert tt.data_source == DataSource.RAILRADAR.value
    assert len(tt.stops) == 3

    origin, ujn, dest = tt.stops
    assert origin.scheduled_arrival is None
    assert origin.scheduled_departure == datetime(2026, 12, 17, 23, 55, tzinfo=IST)
    assert origin.day_offset == 0

    assert ujn.scheduled_arrival == datetime(2026, 12, 18, 0, 55, tzinfo=IST)
    assert ujn.scheduled_departure == datetime(2026, 12, 18, 1, 0, tzinfo=IST)
    assert ujn.day_offset == 1
    assert ujn.platform is None

    assert dest.scheduled_departure is None
    assert dest.scheduled_arrival == datetime(2026, 12, 18, 14, 20, tzinfo=IST)

    # Second call uses 24h schedule cache (no extra HTTP call).
    tt2 = provider.get_timetable("12919", service_date + timedelta(days=1))
    assert tt2 is not None
    assert len(calls) == 1


def test_live_status_normalization_and_stale_handling(db):
    now = datetime(2026, 12, 17, 12, 0, tzinfo=IST)
    fresh_updated = now - timedelta(minutes=2)

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.params.get("date") == "2026-12-17"
        return httpx.Response(
            200,
            json=_sample_live_payload(fresh_updated, delay=25),
            headers={
                "X-RateLimit-Limit-Month": "500",
                "X-RateLimit-Remaining-Month": "499",
                "X-RateLimit-Limit-Min": "30",
                "X-RateLimit-Remaining-Min": "29",
            },
        )

    quota = RailRadarQuotaManager()
    client = RailRadarClient(
        api_key="rr_test_key",
        quota_manager=quota,
        transport=httpx.MockTransport(handler),
    )
    provider = RailRadarProvider(db, client=client, quota_manager=quota)

    status = provider.get_running_status("12919", date(2026, 12, 17), now=now)
    assert status is not None
    assert status.status is TrainStatus.DELAYED
    assert status.delay_minutes == 25
    assert status.current_station_code == "INDB"
    assert status.next_station_code == "UJN"
    assert status.source_updated_at == fresh_updated
    assert status.fetched_at == now
    assert status.provider_trace_id == "trace-live-1"
    assert status.is_live is True
    assert status.data_source == DataSource.RAILRADAR.value
    assert status.is_stale(now) is False

    # Quota headers recorded and no secret exposed in snapshot.
    snap = quota.snapshot(now=now)
    assert snap["monthly_remaining"] == 499
    assert snap["minute_remaining"] == 29
    assert "rr_test_key" not in json.dumps(snap)

    # Same status later becomes stale relative to source_updated_at.
    later = now + timedelta(minutes=30)
    assert status.is_stale(later) is True

    # Missing platform transfer time remains unknown in risk engine.
    transfer = provider.get_transfer_estimate("UJN", None, "3")
    assert transfer.minutes is None
    assessment = evaluate_connection(
        ConnectionRiskContext(
            first_train_number="12919",
            connecting_train_number="12951",
            interchange_station_code="UJN",
            interchange_station_name="Ujjain Junction",
            first_train_scheduled_arrival=datetime(2026, 12, 18, 0, 55, tzinfo=IST),
            first_train_estimated_arrival=status.expected_arrival,
            connecting_scheduled_departure=datetime(2026, 12, 18, 2, 0, tzinfo=IST),
            boarding_cutoff_minutes=10,
            platform_transfer_minutes=transfer.minutes,
            transfer_source=transfer.source,
            safety_buffer_minutes=8.0,
            from_platform=None,
            to_platform="3",
            data_captured_at=status.captured_at,
            data_source=status.data_source,
            is_live=True,
            provider_confidence=status.confidence,
            now=now,
        )
    )
    assert assessment.risk_level is RiskLevel.UNKNOWN


def test_missing_source_updated_at_never_treated_as_fresh(db):
    now = datetime(2026, 12, 17, 12, 0, tzinfo=IST)
    payload = {
        "success": True,
        "data": {
            "trainNumber": "12919",
            "status": "RUNNING",
            "runningDelayMinutes": 0,
        },
        "meta": {},
    }

    client = RailRadarClient(
        api_key="rr_test_key",
        transport=httpx.MockTransport(lambda req: httpx.Response(200, json=payload)),
    )
    provider = RailRadarProvider(db, client=client, quota_manager=client.quota)
    status = provider.get_running_status("12919", date(2026, 12, 17), now=now)
    assert status is not None
    assert status.source_updated_at is None
    assert status.status is TrainStatus.UNKNOWN
    assert status.is_stale(now) is True


@pytest.mark.parametrize(
    ("status_code", "exc_type"),
    [
        (401, RailRadarAuthError),
        (403, RailRadarAuthError),
        (404, RailRadarNotFoundError),
        (422, RailRadarValidationError),
    ],
)
def test_non_retried_http_errors_and_no_secret_leak(status_code, exc_type):
    attempts = 0
    secret = "rr_super_secret_token_123"

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return httpx.Response(status_code, json={"success": False, "error": "fail"})

    client = RailRadarClient(
        api_key=secret,
        max_retries=2,
        backoff_base_seconds=0.0,
        transport=httpx.MockTransport(handler),
    )
    with pytest.raises(exc_type) as exc_info:
        run_sync(client.get_train_schedule("12919"))
    assert attempts == 1
    assert secret not in str(exc_info.value)


def test_429_honors_retry_after_and_counts_quota():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, headers={"Retry-After": "45"}, json={"success": False})

    client = RailRadarClient(
        api_key="rr_test_key",
        max_retries=2,
        transport=httpx.MockTransport(handler),
    )
    with pytest.raises(RailRadarRateLimitError) as exc_info:
        run_sync(client.get_train_live("12919", date(2026, 12, 17)))
    assert exc_info.value.retry_after_seconds == 45.0
    snap = client.quota.snapshot()
    assert snap["monthly_used"] == 1
    assert snap["minute_exhausted"] is True


def test_5xx_timeout_and_malformed_json():
    attempts = 0

    def handler_503(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return httpx.Response(503, text="upstream down")

    client_503 = RailRadarClient(
        api_key="rr_test_key",
        max_retries=2,
        backoff_base_seconds=0.0,
        transport=httpx.MockTransport(handler_503),
    )
    with pytest.raises(RailRadarUpstreamError):
        run_sync(client_503.get_train_schedule("12919"))
    assert attempts == 3
    assert client_503.quota.snapshot()["monthly_used"] == 3

    def handler_timeout(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out")

    client_to = RailRadarClient(
        api_key="rr_test_key",
        max_retries=1,
        backoff_base_seconds=0.0,
        transport=httpx.MockTransport(handler_timeout),
    )
    with pytest.raises(RailRadarTimeoutError):
        run_sync(client_to.get_train_schedule("12919"))

    client_bad_json = RailRadarClient(
        api_key="rr_test_key",
        transport=httpx.MockTransport(lambda req: httpx.Response(200, content=b"{bad json")),
    )
    with pytest.raises(RailRadarResponseError):
        run_sync(client_bad_json.get_train_schedule("12919"))


def test_quota_stops_nonessential_requests_and_retains_last_known_live(db):
    now = datetime(2026, 12, 17, 12, 0, tzinfo=IST)
    quota = RailRadarQuotaManager(monthly_limit=10, minute_limit=30, live_ttl_seconds=60)
    should_fail = False

    def handler(request: httpx.Request) -> httpx.Response:
        if should_fail:
            return httpx.Response(503, text="unavailable")
        return httpx.Response(200, json=_sample_live_payload(now - timedelta(minutes=1), delay=12))

    client = RailRadarClient(
        api_key="rr_test_key",
        max_retries=0,
        quota_manager=quota,
        transport=httpx.MockTransport(handler),
    )
    provider = RailRadarProvider(
        db, client=client, quota_manager=quota, fallback_to_mock=False
    )

    first = provider.get_running_status("12919", date(2026, 12, 17), now=now)
    assert first is not None
    assert first.delay_minutes == 12

    # Advance past live TTL, then fail upstream: last known live observation is retained.
    should_fail = True
    later = now + timedelta(minutes=5)
    retained = provider.get_running_status("12919", date(2026, 12, 17), now=later)
    assert retained is not None
    assert retained.source_updated_at == now - timedelta(minutes=1)
    assert retained.delay_minutes == 12

    # Exhaust monthly quota down to reserve; non-essential calls are blocked.
    for _ in range(5):
        quota.record_attempt("/v1/trains/12919/live", 200, now=later)
    with pytest.raises(QuotaExhaustedError):
        quota.check_quota(essential=False, now=later)


def test_concurrent_duplicate_requests_are_deduplicated(db):
    calls = 0
    now = datetime(2026, 12, 17, 12, 0, tzinfo=IST)

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        time.sleep(0.05)
        return httpx.Response(200, json=_sample_live_payload(now, delay=5))

    quota = RailRadarQuotaManager()
    client = RailRadarClient(
        api_key="rr_test_key",
        quota_manager=quota,
        transport=httpx.MockTransport(handler),
    )
    provider = RailRadarProvider(db, client=client, quota_manager=quota)

    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        futures = [
            pool.submit(provider.get_running_status, "12919", date(2026, 12, 17), now=now)
            for _ in range(4)
        ]
        results = [f.result() for f in futures]

    assert all(res is not None and res.delay_minutes == 5 for res in results)
    assert calls == 1


def test_explicit_mock_fallback_is_labelled_simulated(db):
    from app.db.seed import upsert_stations, upsert_trains
    from app.models import Train, TrainStatusSnapshot

    stations = upsert_stations(db)
    upsert_trains(db, stations)
    # Isolate from earlier tests that persist live snapshots for this service.
    train = db.scalar(select(Train).where(Train.number == "FM1001"))
    if train is not None:
        db.query(TrainStatusSnapshot).filter(
            TrainStatusSnapshot.train_id == train.id,
            TrainStatusSnapshot.service_date == date(2026, 12, 17),
        ).delete(synchronize_session=False)
        db.commit()
    now = datetime(2026, 12, 17, 12, 0, tzinfo=IST)
    client = RailRadarClient(
        api_key="rr_test_key",
        max_retries=0,
        transport=httpx.MockTransport(lambda req: httpx.Response(503, text="down")),
    )
    # Without fallback_to_mock, returns None (UNKNOWN in monitor/risk engine).
    provider_no_fb = RailRadarProvider(
        db, client=client, quota_manager=client.quota, fallback_to_mock=False
    )
    assert provider_no_fb.get_running_status("FM1001", date(2026, 12, 17), now=now) is None

    # With fallback_to_mock=True, returns simulated data clearly marked is_live=False.
    provider_fb = RailRadarProvider(
        db, client=client, quota_manager=client.quota, fallback_to_mock=True
    )
    fb_status = provider_fb.get_running_status("FM1001", date(2026, 12, 17), now=now)
    assert fb_status is not None
    assert fb_status.is_live is False
    assert fb_status.data_source == DataSource.SIMULATED.value


def test_live_provider_does_not_reuse_fictional_walk_times(db, monkeypatch):
    monkeypatch.setattr(settings, "railradar_api_key", "test-no-network")
    transfer = RailRadarProvider(db).get_transfer_estimate("MAS", "8", "3")
    assert transfer.minutes is None
    assert transfer.source == "unverified_station"
