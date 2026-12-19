"""Phase 9 mocked-provider load and coordination benchmark.

Run against a temporary, migrated, seeded PostgreSQL database:
    .venv/bin/python scripts/phase9_load_test.py --api-url http://127.0.0.1:18031

This script never calls the real RailRadar API. It simulates multiple worker
processes/threads sharing the temporary database, quota rows, cache, and lease.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import threading
import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import httpx

from app.core.constants import MonitoringState
from app.db.seed import upsert_stations, upsert_trains
from app.db.session import SessionLocal
from app.models import Journey, JourneyLeg, User
from app.services.monitoring_scheduler import (
    pause_monitoring,
    run_locked_monitoring_cycle,
)
from app.services.train_data.quota import RailRadarQuotaManager
from app.services.train_data.railradar import RailRadarProvider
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
                    "departure": "06:00",
                    "departureDay": 1,
                },
                {
                    "sequence": 2,
                    "station": {"code": to_code, "name": to_code},
                    "arrival": "09:00",
                    "arrivalDay": 1,
                },
            ],
        },
        "meta": {"traceId": f"load-sched-{number}"},
    }


def _live_json(number: str, updated_at: datetime) -> dict:
    return {
        "success": True,
        "data": {
            "trainNumber": number,
            "status": "RUNNING",
            "delayMinutes": 0,
            "lastUpdatedAt": updated_at.isoformat(),
            "currentLocation": {"stationCode": "SBC", "stationName": "KSR Bengaluru"},
            "nextHalt": {"stationCode": "MAS", "stationName": "MGR Chennai Central"},
            "exceptions": [],
        },
        "meta": {"traceId": f"load-live-{number}"},
    }


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, int(round((pct / 100.0) * (len(ordered) - 1))))
    return round(ordered[index], 2)


def _create_load_journeys(
    *, count: int, paused: int, completed: int
) -> tuple[User, list[Journey], int]:
    now = datetime.now(UTC)
    # Fixed future mid-day window keeps both legs on the same service dates.
    base_dep = (now + timedelta(days=2)).replace(hour=6, minute=0, second=0, microsecond=0)
    with SessionLocal() as db:
        user = User(
            email=f"phase9-load-{uuid.uuid4().hex[:8]}@example.com",
            full_name="Phase 9 Load",
            password_hash="not-used",
            is_demo=False,
        )
        db.add(user)
        db.flush()
        stations = upsert_stations(db)
        trains = {t.number: t for t in upsert_trains(db, stations)}
        created: list[Journey] = []
        active_count = 0
        for idx in range(count):
            is_paused = idx < paused
            is_completed = paused <= idx < paused + completed
            dep1 = base_dep if not is_completed else now - timedelta(hours=12 + idx)
            arr1 = dep1 + timedelta(hours=2)
            dep2 = arr1 + timedelta(minutes=45 + (idx % 5) * 15)
            arr2 = dep2 + timedelta(hours=2)
            state = MonitoringState.ACTIVE.value
            if is_completed:
                state = MonitoringState.COMPLETED.value
            if is_paused:
                state = MonitoringState.ACTIVE.value
            journey = Journey(
                user_id=user.id,
                name=f"Phase 9 Load {idx}",
                travel_date=dep1.astimezone(IST).date(),
                status="active",
                monitoring_state=state,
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
            if is_paused:
                pause_monitoring(db, journey)
            elif not is_completed:
                active_count += 1
            created.append(journey)
        return user, created, active_count


def run_monitoring_benchmark(
    *, workers: int, journeys: int, rounds: int, http_delay: float = 0.05
) -> dict[str, Any]:
    user, all_journeys, active_count = _create_load_journeys(
        count=journeys, paused=1, completed=1
    )
    calls: list[str] = []
    calls_lock = threading.Lock()

    def handler(request: httpx.Request) -> httpx.Response:
        with calls_lock:
            calls.append(request.url.path)
        time.sleep(http_delay)
        if "/between/" in request.url.path or "/lookup/" in request.url.path:
            return httpx.Response(200, json={"success": True, "data": []})
        parts = request.url.path.split("/")
        num = parts[3]
        if request.url.path.endswith("/live"):
            return httpx.Response(200, json=_live_json(num, datetime.now(UTC)))
        route = {"FM1001": ("SBC", "MAS"), "FM2001": ("MAS", "BZA")}
        from_code, to_code = route.get(num, ("SBC", "MAS"))
        return httpx.Response(200, json=_schedule_json(num, from_code, to_code))

    barrier = threading.Barrier(workers)
    results: list[dict[str, Any]] = []
    worker_snapshots: list[dict[str, Any]] = []
    results_lock = threading.Lock()

    def worker(worker_idx: int) -> None:
        quota = RailRadarQuotaManager(
            monthly_limit=500, minute_limit=30, schedule_ttl_seconds=86400, live_ttl_seconds=900
        )
        client = RailRadarClient(
            api_key="rr_load_mock_key",
            max_retries=0,
            quota_manager=quota,
            transport=httpx.MockTransport(handler),
        )
        with SessionLocal() as worker_db:
            provider = RailRadarProvider(
                worker_db, client=client, quota_manager=quota, fallback_to_mock=False
            )
            service = TrainDataService(worker_db, provider=provider)
            for round_idx in range(rounds):
                barrier.wait()
                started = time.perf_counter()
                summary = run_locked_monitoring_cycle(
                    worker_id=f"load-worker-{worker_idx}",
                    force=True,
                    data_service=service,
                )
                elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
                with results_lock:
                    results.append(
                        {
                            "worker": worker_idx,
                            "round": round_idx,
                            "elapsed_ms": elapsed_ms,
                            "skipped_locked": summary.skipped_locked,
                            "eligible": summary.eligible,
                            "checked": summary.checked,
                            "skipped_completed": summary.skipped_completed,
                            "errors": summary.errors,
                            "lease_lost": summary.lease_lost,
                            "stopped_quota": summary.stopped_quota,
                            "cycle_id": summary.cycle_id,
                        }
                    )
            worker_final = quota.snapshot()
            with results_lock:
                worker_snapshots.append(worker_final)

    started_all = time.perf_counter()
    errors: list[str] = []
    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
            futures = [pool.submit(worker, idx) for idx in range(workers)]
            for future in futures:
                try:
                    future.result()
                except Exception as exc:  # pragma: no cover - benchmark diagnostics
                    errors.append(f"{type(exc).__name__}: {exc}")
    finally:
        with SessionLocal() as db:
            for journey in all_journeys:
                row = db.get(Journey, journey.id)
                if row is not None:
                    db.delete(row)
            db.commit()
            row = db.get(User, user.id)
            if row is not None:
                db.delete(row)
                db.commit()

    total_elapsed_ms = round((time.perf_counter() - started_all) * 1000, 2)
    # Quota/cache final state must be read before cleanup only for rows; rows are not
    # deleted by journey cleanup. Read the persistent snapshot from a fresh manager.
    quota_snapshot = RailRadarQuotaManager(monthly_limit=500, minute_limit=30).snapshot()
    acquired = [item for item in results if not item["skipped_locked"]]
    skipped_locked = [item for item in results if item["skipped_locked"]]
    durations = [item["elapsed_ms"] for item in acquired]
    unique_resources = 4  # 2 schedules + 2 live (train, service_date) pairs
    return {
        "workers": workers,
        "journeys": journeys,
        "active_monitorable_journeys": active_count,
        "rounds": rounds,
        "cycles_attempted": workers * rounds,
        "cycles_acquired": len(acquired),
        "cycles_skipped_locked": len(skipped_locked),
        "lease_contention_rate": round(
            len(skipped_locked) / (workers * rounds), 4
        )
        if workers * rounds
        else 0.0,
        "total_checked": sum(item["checked"] for item in acquired),
        "total_errors": sum(item["errors"] for item in results) + len(errors),
        "worker_exceptions": errors,
        "lease_lost_count": sum(1 for item in results if item["lease_lost"]),
        "stopped_quota_count": sum(1 for item in results if item["stopped_quota"]),
        "upstream_http_calls": len(calls),
        "expected_unique_provider_resources": unique_resources,
        "duplicate_polling_ratio": round(len(calls) / unique_resources, 3),
        "duration_ms_total": total_elapsed_ms,
        "cycle_ms_p50": _percentile(durations, 50),
        "cycle_ms_p95": _percentile(durations, 95),
        "cycle_ms_max": max(durations) if durations else 0.0,
        "final_quota_monthly_used": quota_snapshot.get("monthly_used"),
        "final_quota_schedule_requests": quota_snapshot.get("schedule_requests"),
        "final_quota_live_requests": quota_snapshot.get("live_requests"),
        "cache_hits_across_workers": sum(item.get("cache_hits", 0) for item in worker_snapshots),
        "cache_misses_across_workers": sum(
            item.get("cache_misses", 0) for item in worker_snapshots
        ),
        "cache_shared_hits_across_workers": sum(
            item.get("cache_shared_hits", 0) for item in worker_snapshots
        ),
        "quota_snapshot_persistence": quota_snapshot.get("persistence"),
    }


def run_api_benchmark(
    *, api_url: str, requests_count: int, concurrency: int
) -> dict[str, Any]:
    endpoints = [
        "/api/v1/health",
        "/api/v1/dashboard/summary",
        "/api/v1/monitoring/status",
        "/api/v1/journeys",
        "/api/v1/trains?limit=20&offset=0",
    ]

    def one_request(idx: int) -> dict[str, Any]:
        endpoint = endpoints[idx % len(endpoints)]
        started = time.perf_counter()
        try:
            with httpx.Client(timeout=15.0) as client:
                response = client.get(f"{api_url}{endpoint}")
            elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
            return {
                "endpoint": endpoint,
                "status": response.status_code,
                "elapsed_ms": elapsed_ms,
                "error": None if response.status_code < 500 else response.text[:200],
            }
        except Exception as exc:
            elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
            return {
                "endpoint": endpoint,
                "status": 0,
                "elapsed_ms": elapsed_ms,
                "error": f"{type(exc).__name__}: {exc}",
            }

    started_all = time.perf_counter()
    with concurrent.futures.ThreadPoolExecutor(max_workers=concurrency) as pool:
        outcomes = list(pool.map(one_request, range(requests_count)))
    total_seconds = time.perf_counter() - started_all
    latencies = [item["elapsed_ms"] for item in outcomes]
    errors = [item for item in outcomes if item["status"] == 0 or item["status"] >= 500]
    by_endpoint: dict[str, list[float]] = {}
    for item in outcomes:
        by_endpoint.setdefault(item["endpoint"], []).append(item["elapsed_ms"])
    return {
        "api_url": api_url,
        "requests": requests_count,
        "concurrency": concurrency,
        "total_seconds": round(total_seconds, 3),
        "requests_per_second": round(requests_count / total_seconds, 2)
        if total_seconds
        else 0.0,
        "http_error_rate": round(len(errors) / requests_count, 4),
        "error_samples": [item["error"] for item in errors[:5]],
        "latency_ms_p50": _percentile(latencies, 50),
        "latency_ms_p95": _percentile(latencies, 95),
        "latency_ms_p99": _percentile(latencies, 99),
        "latency_ms_max": round(max(latencies), 2) if latencies else 0.0,
        "by_endpoint": {
            endpoint: {
                "count": len(values),
                "p50": _percentile(values, 50),
                "p95": _percentile(values, 95),
            }
            for endpoint, values in sorted(by_endpoint.items())
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Fog Mode Phase 9 mocked load benchmark")
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--journeys", type=int, default=12)
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--http-delay", type=float, default=0.05)
    parser.add_argument("--api-url", default="")
    parser.add_argument("--api-requests", type=int, default=100)
    parser.add_argument("--api-concurrency", type=int, default=12)
    args = parser.parse_args()

    output: dict[str, Any] = {
        "monitoring": run_monitoring_benchmark(
            workers=args.workers,
            journeys=args.journeys,
            rounds=args.rounds,
            http_delay=args.http_delay,
        )
    }
    if args.api_url:
        output["api"] = run_api_benchmark(
            api_url=args.api_url,
            requests_count=args.api_requests,
            concurrency=args.api_concurrency,
        )
    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()
