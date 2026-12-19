"""Persistent, atomic request accounting, rate-limit tracking, and caching for RailRadar."""

from __future__ import annotations

import logging
import threading
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.constants import TrainStatus
from app.db.session import SessionLocal
from app.models import RailRadarCacheEntry, RailRadarQuotaMonth, RailRadarRequestLog
from app.services.train_data.types import RunningStatus

logger = logging.getLogger(__name__)


class QuotaExhaustedError(RuntimeError):
    """Raised when RailRadar monthly or per-minute quota is exhausted."""

    def __init__(self, scope: str, message: str) -> None:
        super().__init__(message)
        self.scope = scope


class QuotaUnavailableError(QuotaExhaustedError):
    """Raised when persistent quota storage cannot be verified (fail-closed)."""


@dataclass(frozen=True)
class QuotaReservation:
    log_id: uuid.UUID
    quota_month_id: uuid.UUID
    category: str


def categorize_endpoint(path: str) -> str:
    """Classify a RailRadar endpoint path into a quota accounting category."""
    cleaned = path.strip().lower()
    if cleaned.endswith("/live"):
        return "live"
    if "/v1/trains/" in cleaned and "/between/" not in cleaned:
        return "schedule"
    if "/lookup/" in cleaned or "/between/" in cleaned:
        return "lookup"
    return "other"


def next_month_reset_date(now: datetime) -> date:
    """Return the first day of the next UTC month when monthly quota resets."""
    utc_now = now.astimezone(UTC)
    if utc_now.month == 12:
        return date(utc_now.year + 1, 1, 1)
    return date(utc_now.year, utc_now.month + 1, 1)


class RailRadarQuotaManager:
    """PostgreSQL-backed atomic quota manager and two-tier cache for RailRadar.

    Uses ``SELECT ... FOR UPDATE`` on ``railradar_quota_months`` so concurrent
    requests across threads and multiple backend workers cannot exceed the
    configured monthly or per-minute limits. Fails closed on database errors.
    """

    def __init__(
        self,
        *,
        monthly_limit: int = 500,
        minute_limit: int = 30,
        emergency_reserve: int | None = None,
        schedule_ttl_seconds: int = 86400,
        live_ttl_seconds: int = 900,
        session_factory: Callable[[], Session] | None = None,
    ) -> None:
        self._lock = threading.Lock()
        self.monthly_limit = max(1, monthly_limit)
        self.minute_limit = max(1, minute_limit)
        default_reserve = max(5, int(self.monthly_limit * 0.05))
        if emergency_reserve is None:
            raw_reserve = getattr(settings, "railradar_emergency_reserve", default_reserve)
        else:
            raw_reserve = emergency_reserve
        self.emergency_reserve = max(0, min(self.monthly_limit, int(raw_reserve)))
        self.schedule_ttl_seconds = max(1, schedule_ttl_seconds)
        self.live_ttl_seconds = max(1, live_ttl_seconds)
        self._session_factory = session_factory or SessionLocal

        self._header_minute_limit: int | None = None
        self._header_minute_remaining: int | None = None
        self._header_minute_recorded_at: datetime | None = None

        self._schedule_cache: dict[str, tuple[datetime, Any]] = {}
        self._live_cache: dict[tuple[str, date], tuple[datetime, Any]] = {}
        self._last_known_live: dict[tuple[str, date], Any] = {}
        self._inflight_events: dict[str, threading.Event] = {}
        self._cache_stats: dict[str, int] = {
            "schedule_local_hits": 0,
            "schedule_shared_hits": 0,
            "schedule_misses": 0,
            "live_local_hits": 0,
            "live_shared_hits": 0,
            "live_misses": 0,
            "last_known_hits": 0,
            "last_known_misses": 0,
        }

    def _ensure_month_row_for_update(
        self, db: Session, year: int, month: int, now: datetime
    ) -> RailRadarQuotaMonth:
        stmt = (
            pg_insert(RailRadarQuotaMonth)
            .values(
                id=uuid.uuid4(),
                year=year,
                month=month,
                monthly_limit=self.monthly_limit,
                requests_used=0,
                schedule_requests=0,
                live_requests=0,
                other_requests=0,
                failed_requests=0,
                created_at=now,
                updated_at=now,
            )
            .on_conflict_do_nothing(constraint="uq_railradar_quota_months_year_month")
        )
        db.execute(stmt)
        row = db.scalar(
            select(RailRadarQuotaMonth)
            .where(RailRadarQuotaMonth.year == year, RailRadarQuotaMonth.month == month)
            .with_for_update()
        )
        assert row is not None
        if row.monthly_limit != self.monthly_limit:
            row.monthly_limit = self.monthly_limit
        return row

    def _effective_monthly_remaining(self, row: RailRadarQuotaMonth) -> int:
        local_remaining = max(0, self.monthly_limit - row.requests_used)
        if row.header_monthly_remaining is not None:
            return min(local_remaining, max(0, row.header_monthly_remaining))
        return local_remaining

    def _effective_minute_remaining(self, db: Session, now: datetime) -> int:
        cutoff = now - timedelta(seconds=60)
        recent_count = (
            db.scalar(
                select(func.count(RailRadarRequestLog.id)).where(
                    RailRadarRequestLog.created_at > cutoff
                )
            )
            or 0
        )
        local_remaining = max(0, self.minute_limit - int(recent_count))
        with self._lock:
            if (
                self._header_minute_remaining is not None
                and self._header_minute_recorded_at is not None
                and (now - self._header_minute_recorded_at).total_seconds() < 60
            ):
                return min(local_remaining, max(0, self._header_minute_remaining))
        return local_remaining

    def check_quota(self, *, essential: bool = True, now: datetime | None = None) -> None:
        """Verify quota is available in persistent storage without reserving a slot."""
        now = (now or datetime.now(UTC)).astimezone(UTC)
        try:
            with self._session_factory() as db:
                row = db.scalar(
                    select(RailRadarQuotaMonth).where(
                        RailRadarQuotaMonth.year == now.year,
                        RailRadarQuotaMonth.month == now.month,
                    )
                )
                if row is not None:
                    monthly_rem = self._effective_monthly_remaining(row)
                else:
                    monthly_rem = self.monthly_limit
                if monthly_rem <= 0:
                    raise QuotaExhaustedError(
                        "monthly", "RailRadar monthly request quota is exhausted."
                    )
                if not essential and monthly_rem <= self.emergency_reserve:
                    raise QuotaExhaustedError(
                        "monthly_reserve",
                        "RailRadar monthly quota is reserved for active journeys.",
                    )
                if self._effective_minute_remaining(db, now) <= 0:
                    raise QuotaExhaustedError(
                        "minute",
                        "RailRadar per-minute rate limit reached; try again shortly.",
                    )
        except QuotaExhaustedError:
            raise
        except SQLAlchemyError as exc:
            logger.exception("railradar_quota_check_db_error")
            raise QuotaUnavailableError(
                "database",
                "RailRadar quota storage unavailable; refusing unverified request.",
            ) from exc

    def reserve_quota(
        self,
        endpoint: str,
        *,
        category: str | None = None,
        essential: bool = True,
        now: datetime | None = None,
    ) -> QuotaReservation:
        """Atomically reserve one RailRadar request slot in PostgreSQL."""
        now = (now or datetime.now(UTC)).astimezone(UTC)
        resolved_category = category or categorize_endpoint(endpoint)
        if resolved_category not in {"schedule", "live", "lookup", "other"}:
            resolved_category = "other"

        try:
            with self._session_factory() as db:
                row = self._ensure_month_row_for_update(db, now.year, now.month, now)
                monthly_rem = self._effective_monthly_remaining(row)
                if monthly_rem <= 0:
                    raise QuotaExhaustedError(
                        "monthly", "RailRadar monthly request quota is exhausted."
                    )
                if not essential and monthly_rem <= self.emergency_reserve:
                    raise QuotaExhaustedError(
                        "monthly_reserve",
                        "RailRadar monthly quota is reserved for active journeys.",
                    )
                if self._effective_minute_remaining(db, now) <= 0:
                    raise QuotaExhaustedError(
                        "minute",
                        "RailRadar per-minute rate limit reached; try again shortly.",
                    )

                row.requests_used += 1
                if resolved_category == "schedule":
                    row.schedule_requests += 1
                elif resolved_category == "live":
                    row.live_requests += 1
                else:
                    row.other_requests += 1
                row.last_request_at = now

                log = RailRadarRequestLog(
                    id=uuid.uuid4(),
                    quota_month_id=row.id,
                    category=resolved_category,
                    endpoint=endpoint[:255],
                    status_code=None,
                    succeeded=False,
                    created_at=now,
                )
                db.add(log)
                db.commit()
                return QuotaReservation(
                    log_id=log.id,
                    quota_month_id=row.id,
                    category=resolved_category,
                )
        except QuotaExhaustedError:
            raise
        except SQLAlchemyError as exc:
            logger.exception("railradar_quota_reserve_db_error")
            raise QuotaUnavailableError(
                "database",
                "RailRadar quota storage unavailable; refusing unverified request.",
            ) from exc

    def finalize_attempt(
        self,
        reservation: QuotaReservation,
        *,
        status_code: int | None,
        succeeded: bool,
        headers: Mapping[str, str] | None = None,
        now: datetime | None = None,
    ) -> None:
        """Record the outcome and rate-limit headers for a reserved request."""
        now = (now or datetime.now(UTC)).astimezone(UTC)
        if headers:
            normalized = {k.lower(): v for k, v in headers.items()}
            with self._lock:
                self._header_minute_limit = self._parse_int(
                    normalized.get("x-ratelimit-limit-min"),
                    self._header_minute_limit,
                )
                parsed_min_rem = self._parse_int(
                    normalized.get("x-ratelimit-remaining-min"),
                    None,
                )
                if parsed_min_rem is not None:
                    self._header_minute_remaining = parsed_min_rem
                    self._header_minute_recorded_at = now
                if status_code == 429:
                    self._header_minute_remaining = 0
                    self._header_minute_recorded_at = now
        else:
            normalized = {}

        try:
            with self._session_factory() as db:
                log = db.get(RailRadarRequestLog, reservation.log_id)
                if log is not None:
                    log.status_code = status_code
                    log.succeeded = succeeded
                row = db.scalar(
                    select(RailRadarQuotaMonth)
                    .where(RailRadarQuotaMonth.id == reservation.quota_month_id)
                    .with_for_update()
                )
                if row is not None:
                    if not succeeded:
                        row.failed_requests += 1
                    if normalized:
                        row.header_monthly_limit = self._parse_int(
                            normalized.get("x-ratelimit-limit-month"),
                            row.header_monthly_limit,
                        )
                        row.header_monthly_remaining = self._parse_int(
                            normalized.get("x-ratelimit-remaining-month"),
                            row.header_monthly_remaining,
                        )
                db.commit()
        except SQLAlchemyError:
            logger.warning("railradar_quota_finalize_db_error")

    def record_attempt(
        self,
        endpoint: str,
        status_code: int | None,
        headers: Mapping[str, str] | None = None,
        *,
        now: datetime | None = None,
    ) -> None:
        """Reserve and immediately finalize a request attempt (compatibility helper)."""
        now = (now or datetime.now(UTC)).astimezone(UTC)
        reservation = self.reserve_quota(endpoint, essential=True, now=now)
        succeeded = status_code is not None and 200 <= status_code < 300
        self.finalize_attempt(
            reservation,
            status_code=status_code,
            succeeded=succeeded,
            headers=headers,
            now=now,
        )

    @staticmethod
    def _parse_int(raw: str | None, fallback: int | None) -> int | None:
        if raw is None:
            return fallback
        try:
            return int(raw.strip())
        except ValueError:
            return fallback

    # ------------------------------------------------------------------ caches
    @staticmethod
    def _serialize_value(value: Any) -> dict[str, Any]:
        if isinstance(value, RunningStatus):
            return {
                "_type": "running_status",
                "train_number": value.train_number,
                "service_date": value.service_date.isoformat(),
                "status": value.status.value,
                "delay_minutes": value.delay_minutes,
                "captured_at": value.captured_at.isoformat(),
                "confidence": value.confidence,
                "data_source": value.data_source,
                "is_live": value.is_live,
                "stale_after_seconds": value.stale_after_seconds,
                "current_station_code": value.current_station_code,
                "next_station_code": value.next_station_code,
                "note": value.note,
                "stop_delays": value.stop_delays,
                "fetched_at": value.fetched_at.isoformat() if value.fetched_at else None,
                "source_updated_at": (
                    value.source_updated_at.isoformat() if value.source_updated_at else None
                ),
                "provider_trace_id": value.provider_trace_id,
                "expected_arrival": (
                    value.expected_arrival.isoformat() if value.expected_arrival else None
                ),
                "actual_arrival": (
                    value.actual_arrival.isoformat() if value.actual_arrival else None
                ),
                "platform": value.platform,
                "stop_platforms": value.stop_platforms,
                "stop_expected_arrivals": {
                    k: v.isoformat() for k, v in value.stop_expected_arrivals.items()
                },
                "stop_actual_arrivals": {
                    k: v.isoformat() for k, v in value.stop_actual_arrivals.items()
                },
            }
        return {"_type": "raw", "data": value}

    @staticmethod
    def _deserialize_value(payload: dict[str, Any]) -> Any:
        if payload.get("_type") != "running_status":
            return payload.get("data")
        return RunningStatus(
            train_number=payload["train_number"],
            service_date=date.fromisoformat(payload["service_date"]),
            status=TrainStatus(payload["status"]),
            delay_minutes=int(payload["delay_minutes"]),
            captured_at=datetime.fromisoformat(payload["captured_at"]),
            confidence=float(payload["confidence"]),
            data_source=payload["data_source"],
            is_live=bool(payload["is_live"]),
            stale_after_seconds=int(payload["stale_after_seconds"]),
            current_station_code=payload.get("current_station_code"),
            next_station_code=payload.get("next_station_code"),
            note=payload.get("note"),
            stop_delays={k: int(v) for k, v in (payload.get("stop_delays") or {}).items()},
            fetched_at=(
                datetime.fromisoformat(payload["fetched_at"])
                if payload.get("fetched_at")
                else None
            ),
            source_updated_at=(
                datetime.fromisoformat(payload["source_updated_at"])
                if payload.get("source_updated_at")
                else None
            ),
            provider_trace_id=payload.get("provider_trace_id"),
            expected_arrival=(
                datetime.fromisoformat(payload["expected_arrival"])
                if payload.get("expected_arrival")
                else None
            ),
            actual_arrival=(
                datetime.fromisoformat(payload["actual_arrival"])
                if payload.get("actual_arrival")
                else None
            ),
            platform=payload.get("platform"),
            stop_platforms=dict(payload.get("stop_platforms") or {}),
            stop_expected_arrivals={
                k: datetime.fromisoformat(v)
                for k, v in (payload.get("stop_expected_arrivals") or {}).items()
            },
            stop_actual_arrivals={
                k: datetime.fromisoformat(v)
                for k, v in (payload.get("stop_actual_arrivals") or {}).items()
            },
        )

    def _db_cache_get(self, cache_key: str, *, now: datetime) -> Any | None:
        try:
            with self._session_factory() as db:
                row = db.get(RailRadarCacheEntry, cache_key)
                if row is None:
                    return None
                if row.expires_at is not None and row.expires_at <= now:
                    return None
                return self._deserialize_value(row.payload)
        except (SQLAlchemyError, KeyError, ValueError, TypeError):
            return None

    def _db_cache_set(
        self,
        cache_key: str,
        value: Any,
        *,
        cached_at: datetime,
        expires_at: datetime | None,
    ) -> None:
        try:
            serialized = self._serialize_value(value)
            with self._session_factory() as db:
                stmt = (
                    pg_insert(RailRadarCacheEntry)
                    .values(
                        cache_key=cache_key,
                        payload=serialized,
                        cached_at=cached_at,
                        expires_at=expires_at,
                    )
                    .on_conflict_do_update(
                        index_elements=["cache_key"],
                        set_={
                            "payload": serialized,
                            "cached_at": cached_at,
                            "expires_at": expires_at,
                        },
                    )
                )
                db.execute(stmt)
                db.commit()
        except SQLAlchemyError:
            logger.debug("railradar_shared_cache_write_failed", extra={"cache_key": cache_key})

    def get_cached_schedule(
        self, train_number: str, *, now: datetime | None = None
    ) -> Any | None:
        now = (now or datetime.now(UTC)).astimezone(UTC)
        key = train_number.strip().upper()
        with self._lock:
            entry = self._schedule_cache.get(key)
            if entry is not None:
                cached_at, value = entry
                if (now - cached_at).total_seconds() <= self.schedule_ttl_seconds:
                    self._cache_stats["schedule_local_hits"] += 1
                    return value
                self._schedule_cache.pop(key, None)
        shared = self._db_cache_get(f"schedule:{key}", now=now)
        if shared is not None:
            with self._lock:
                self._schedule_cache[key] = (now, shared)
                self._cache_stats["schedule_shared_hits"] += 1
            return shared
        with self._lock:
            self._cache_stats["schedule_misses"] += 1
        return None

    def set_cached_schedule(
        self, train_number: str, value: Any, *, now: datetime | None = None
    ) -> None:
        now = (now or datetime.now(UTC)).astimezone(UTC)
        key = train_number.strip().upper()
        with self._lock:
            self._schedule_cache[key] = (now, value)
        self._db_cache_set(
            f"schedule:{key}",
            value,
            cached_at=now,
            expires_at=now + timedelta(seconds=self.schedule_ttl_seconds),
        )

    def get_cached_live(
        self, train_number: str, service_date: date, *, now: datetime | None = None
    ) -> Any | None:
        now = (now or datetime.now(UTC)).astimezone(UTC)
        key = (train_number.strip().upper(), service_date)
        with self._lock:
            entry = self._live_cache.get(key)
            if entry is not None:
                cached_at, value = entry
                if (now - cached_at).total_seconds() <= self.live_ttl_seconds:
                    self._cache_stats["live_local_hits"] += 1
                    return value
                self._live_cache.pop(key, None)
        shared = self._db_cache_get(f"live:{key[0]}:{service_date.isoformat()}", now=now)
        if shared is not None:
            with self._lock:
                self._live_cache[key] = (now, shared)
                self._cache_stats["live_shared_hits"] += 1
            return shared
        with self._lock:
            self._cache_stats["live_misses"] += 1
        return None

    def set_cached_live(
        self, train_number: str, service_date: date, value: Any, *, now: datetime | None = None
    ) -> None:
        now = (now or datetime.now(UTC)).astimezone(UTC)
        key = (train_number.strip().upper(), service_date)
        with self._lock:
            self._live_cache[key] = (now, value)
            self._last_known_live[key] = value
        self._db_cache_set(
            f"live:{key[0]}:{service_date.isoformat()}",
            value,
            cached_at=now,
            expires_at=now + timedelta(seconds=self.live_ttl_seconds),
        )
        self._db_cache_set(
            f"last_live:{key[0]}:{service_date.isoformat()}",
            value,
            cached_at=now,
            expires_at=None,
        )

    def get_last_known_live(self, train_number: str, service_date: date) -> Any | None:
        key = (train_number.strip().upper(), service_date)
        with self._lock:
            local = self._last_known_live.get(key)
        if local is not None:
            with self._lock:
                self._cache_stats["last_known_hits"] += 1
            return local
        retained = self._db_cache_get(
            f"last_live:{key[0]}:{service_date.isoformat()}", now=datetime.now(UTC)
        )
        stat_key = "last_known_hits" if retained is not None else "last_known_misses"
        with self._lock:
            self._cache_stats[stat_key] += 1
        return retained

    # --------------------------------------------------------- single-flight
    def acquire_inflight(self, key: str) -> tuple[bool, threading.Event]:
        """Coordinate concurrent requests for the same resource key."""
        with self._lock:
            existing = self._inflight_events.get(key)
            if existing is not None:
                return False, existing
            event = threading.Event()
            self._inflight_events[key] = event
            return True, event

    def release_inflight(self, key: str, event: threading.Event) -> None:
        with self._lock:
            if self._inflight_events.get(key) is event:
                self._inflight_events.pop(key, None)
        event.set()

    def snapshot(self, *, now: datetime | None = None) -> dict[str, Any]:
        """Return safe persistent quota & cache diagnostics (never contains secrets)."""
        now = (now or datetime.now(UTC)).astimezone(UTC)
        reset_on = next_month_reset_date(now).isoformat()
        with self._lock:
            sched_entries = len(self._schedule_cache)
            live_entries = len(self._live_cache)
            retained_entries = len(self._last_known_live)
            stats = dict(self._cache_stats)

        schedule_hits = stats["schedule_local_hits"] + stats["schedule_shared_hits"]
        live_hits = stats["live_local_hits"] + stats["live_shared_hits"]
        cache_hits = schedule_hits + live_hits
        cache_misses = stats["schedule_misses"] + stats["live_misses"]
        cache_lookups = cache_hits + cache_misses
        cache_metrics = {
            "cache_hits": cache_hits,
            "cache_misses": cache_misses,
            "cache_hit_rate": round(cache_hits / cache_lookups, 4) if cache_lookups else 0.0,
            "cache_shared_hits": stats["schedule_shared_hits"] + stats["live_shared_hits"],
            "schedule_cache_hits": schedule_hits,
            "schedule_cache_misses": stats["schedule_misses"],
            "live_cache_hits": live_hits,
            "live_cache_misses": stats["live_misses"],
            "last_known_live_hits": stats["last_known_hits"],
            "last_known_live_misses": stats["last_known_misses"],
        }

        try:
            with self._session_factory() as db:
                row = db.scalar(
                    select(RailRadarQuotaMonth).where(
                        RailRadarQuotaMonth.year == now.year,
                        RailRadarQuotaMonth.month == now.month,
                    )
                )
                minute_rem = self._effective_minute_remaining(db, now)
                recent_logs = db.scalars(
                    select(RailRadarRequestLog)
                    .order_by(RailRadarRequestLog.created_at.desc())
                    .limit(10)
                ).all()
                last_success = db.scalar(
                    select(func.max(RailRadarRequestLog.created_at)).where(
                        RailRadarRequestLog.succeeded.is_(True)
                    )
                )
                last_cache_write = db.scalar(
                    select(func.max(RailRadarCacheEntry.cached_at))
                )
                monthly_used = row.requests_used if row else 0
                monthly_limit = (row.header_monthly_limit if row else None) or self.monthly_limit
                monthly_rem = (
                    self._effective_monthly_remaining(row) if row else self.monthly_limit
                )
                return {
                    "persistence": "postgresql",
                    "monthly_limit": monthly_limit,
                    "monthly_used": monthly_used,
                    "monthly_remaining": monthly_rem,
                    "monthly_exhausted": monthly_rem <= 0,
                    "emergency_reserve": self.emergency_reserve,
                    "reserve_reached": monthly_rem <= self.emergency_reserve,
                    "schedule_requests": row.schedule_requests if row else 0,
                    "live_requests": row.live_requests if row else 0,
                    "other_requests": row.other_requests if row else 0,
                    "failed_requests": row.failed_requests if row else 0,
                    "reset_date": reset_on,
                    "minute_limit": self._header_minute_limit or self.minute_limit,
                    "minute_remaining": minute_rem,
                    "minute_exhausted": minute_rem <= 0,
                    "schedule_cache_entries": sched_entries,
                    "live_cache_entries": live_entries,
                    "retained_live_entries": retained_entries,
                    **cache_metrics,
                    "last_successful_provider_update_at": (
                        last_success.isoformat() if last_success else None
                    ),
                    "last_cache_update_at": (
                        last_cache_write.isoformat() if last_cache_write else None
                    ),
                    "recent_attempts": [
                        {
                            "category": log.category,
                            "endpoint": log.endpoint,
                            "timestamp": log.created_at.isoformat(),
                            "status_code": log.status_code,
                            "succeeded": log.succeeded,
                        }
                        for log in recent_logs
                    ],
                }
        except SQLAlchemyError:
            logger.exception("railradar_quota_snapshot_db_error")
            return {
                "persistence": "unavailable",
                "monthly_limit": self.monthly_limit,
                "monthly_used": None,
                "monthly_remaining": 0,
                "monthly_exhausted": True,
                "emergency_reserve": self.emergency_reserve,
                "reserve_reached": True,
                "reset_date": reset_on,
                "minute_limit": self.minute_limit,
                "minute_remaining": 0,
                "minute_exhausted": True,
                "schedule_cache_entries": sched_entries,
                "live_cache_entries": live_entries,
                "retained_live_entries": retained_entries,
                **cache_metrics,
                "last_successful_provider_update_at": None,
                "last_cache_update_at": None,
                "recent_attempts": [],
            }
