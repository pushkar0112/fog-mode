"""Tests for PostgreSQL-backed persistent, atomic RailRadar quota management."""

from __future__ import annotations

import concurrent.futures
from datetime import UTC, datetime

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.exc import OperationalError

from app.models import RailRadarQuotaMonth
from app.services.train_data.quota import (
    QuotaExhaustedError,
    QuotaUnavailableError,
    RailRadarQuotaManager,
)
from app.services.train_data.railradar_client import (
    RailRadarClient,
    RailRadarUpstreamError,
    run_sync,
)


def test_concurrent_reservations_never_exceed_limit():
    now = datetime(2026, 12, 17, 12, 0, tzinfo=UTC)
    quota = RailRadarQuotaManager(monthly_limit=5, minute_limit=30, emergency_reserve=0)

    def attempt(idx: int) -> bool:
        try:
            quota.reserve_quota(f"/v1/trains/1295{idx}", category="schedule", now=now)
            return True
        except QuotaExhaustedError:
            return False

    with concurrent.futures.ThreadPoolExecutor(max_workers=12) as pool:
        outcomes = list(pool.map(attempt, range(12)))

    assert sum(outcomes) == 5
    snap = quota.snapshot(now=now)
    assert snap["monthly_used"] == 5
    assert snap["monthly_remaining"] == 0
    assert snap["monthly_exhausted"] is True
    assert snap["schedule_requests"] == 5


def test_multiple_workers_share_persistent_quota_and_survive_restart():
    now = datetime(2026, 12, 17, 12, 0, tzinfo=UTC)
    worker_a = RailRadarQuotaManager(monthly_limit=4, minute_limit=30, emergency_reserve=1)
    worker_b = RailRadarQuotaManager(monthly_limit=4, minute_limit=30, emergency_reserve=1)

    worker_a.reserve_quota("/v1/trains/12951", category="schedule", now=now)
    worker_b.reserve_quota("/v1/trains/12951/live", category="live", now=now)
    worker_a.reserve_quota("/v1/lookup/search/trains", category="lookup", essential=False, now=now)

    # 1 remaining == emergency_reserve (1): non-essential blocked on worker_b, essential allowed.
    with pytest.raises(QuotaExhaustedError):
        worker_b.reserve_quota(
            "/v1/lookup/search/stations", category="lookup", essential=False, now=now
        )

    worker_b.reserve_quota("/v1/trains/12951/live", category="live", essential=True, now=now)

    # Simulated process restart: fresh manager sees full persistent state.
    restarted = RailRadarQuotaManager(monthly_limit=4, minute_limit=30, emergency_reserve=1)
    snap = restarted.snapshot(now=now)
    assert snap["persistence"] == "postgresql"
    assert snap["monthly_used"] == 4
    assert snap["monthly_remaining"] == 0
    assert snap["monthly_exhausted"] is True
    assert snap["schedule_requests"] == 1
    assert snap["live_requests"] == 2
    assert snap["other_requests"] == 1
    assert snap["reset_date"] == "2027-01-01"


def test_monthly_rollover_preserves_historical_records(db):
    dec_now = datetime(2026, 12, 31, 23, 55, tzinfo=UTC)
    jan_now = datetime(2027, 1, 1, 0, 5, tzinfo=UTC)
    quota = RailRadarQuotaManager(monthly_limit=500, minute_limit=30, emergency_reserve=25)

    quota.reserve_quota("/v1/trains/12951", category="schedule", now=dec_now)
    quota.reserve_quota("/v1/trains/12951/live", category="live", now=dec_now)

    dec_snap = quota.snapshot(now=dec_now)
    assert dec_snap["monthly_used"] == 2
    assert dec_snap["reset_date"] == "2027-01-01"

    quota.reserve_quota("/v1/trains/12951/live", category="live", now=jan_now)
    jan_snap = quota.snapshot(now=jan_now)
    assert jan_snap["monthly_used"] == 1
    assert jan_snap["monthly_remaining"] == 499
    assert jan_snap["reset_date"] == "2027-02-01"

    # Historical December record remains untouched in PostgreSQL.
    dec_row = db.scalar(
        select(RailRadarQuotaMonth).where(
            RailRadarQuotaMonth.year == 2026, RailRadarQuotaMonth.month == 12
        )
    )
    assert dec_row is not None
    assert dec_row.requests_used == 2
    assert dec_row.schedule_requests == 1
    assert dec_row.live_requests == 1


def test_failed_provider_requests_are_accounted_for():
    quota = RailRadarQuotaManager(monthly_limit=500, minute_limit=30)
    client = RailRadarClient(
        api_key="rr_test_key",
        max_retries=1,
        backoff_base_seconds=0.0,
        quota_manager=quota,
        transport=httpx.MockTransport(lambda req: httpx.Response(503, text="down")),
    )
    with pytest.raises(RailRadarUpstreamError):
        run_sync(client.get_train_schedule("12951"))

    snap = quota.snapshot()
    assert snap["monthly_used"] == 2
    assert snap["schedule_requests"] == 2
    assert snap["failed_requests"] == 2


def test_database_error_fails_closed():
    class BrokenSession:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def execute(self, *args, **kwargs):
            raise OperationalError("SELECT 1", {}, Exception("db down"))

        def scalar(self, *args, **kwargs):
            raise OperationalError("SELECT 1", {}, Exception("db down"))

    quota = RailRadarQuotaManager(session_factory=BrokenSession)

    with pytest.raises(QuotaUnavailableError):
        quota.check_quota()

    with pytest.raises(QuotaUnavailableError):
        quota.reserve_quota("/v1/trains/12951", category="schedule")

    snap = quota.snapshot()
    assert snap["persistence"] == "unavailable"
    assert snap["monthly_exhausted"] is True
    assert snap["monthly_remaining"] == 0
