"""RailRadar live train data provider implementation."""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.constants import DataSource, TrainStatus
from app.models import Station
from app.services.train_data.base import TrainDataProvider
from app.services.train_data.mock import MockTrainDataProvider
from app.services.train_data.quota import QuotaExhaustedError, RailRadarQuotaManager
from app.services.train_data.railradar_client import (
    RailRadarAuthError,
    RailRadarClient,
    RailRadarConfigError,
    RailRadarError,
    RailRadarNotFoundError,
    run_sync,
)
from app.services.train_data.types import (
    ProviderHealth,
    RunningStatus,
    StationInfo,
    Timetable,
    TimetableStop,
    TransferEstimate,
)

logger = logging.getLogger(__name__)

IST = ZoneInfo("Asia/Kolkata")

_SHARED_QUOTA: RailRadarQuotaManager | None = None


def get_shared_quota_manager() -> RailRadarQuotaManager:
    """Return the process-wide RailRadar quota and cache manager."""
    global _SHARED_QUOTA
    if _SHARED_QUOTA is None:
        _SHARED_QUOTA = RailRadarQuotaManager(
            monthly_limit=settings.railradar_monthly_request_limit,
            minute_limit=settings.railradar_minute_request_limit,
            emergency_reserve=settings.railradar_emergency_reserve,
            schedule_ttl_seconds=settings.railradar_schedule_cache_ttl_seconds,
            live_ttl_seconds=settings.railradar_poll_interval_seconds,
        )
    return _SHARED_QUOTA


def reset_shared_quota_manager() -> None:
    """Reset the shared quota manager (primarily for tests)."""
    global _SHARED_QUOTA
    _SHARED_QUOTA = None


def _stable_uuid(prefix: str, key: str) -> uuid.UUID:
    return uuid.uuid5(uuid.NAMESPACE_DNS, f"fogmode.railradar.{prefix}.{key.upper()}")


def _parse_hhmm(value: str | None) -> time | None:
    if not value or not isinstance(value, str):
        return None
    parts = value.strip().split(":")
    if len(parts) < 2:
        return None
    try:
        return time(hour=int(parts[0]), minute=int(parts[1]))
    except ValueError:
        return None


def _parse_iso_datetime(value: str | None) -> datetime | None:
    if not value or not isinstance(value, str):
        return None
    cleaned = value.strip()
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(cleaned)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=IST)
    return parsed


def _combine_service_dt(
    service_date: date, day_number: Any, hhmm: str | None
) -> tuple[datetime | None, int]:
    parsed_time = _parse_hhmm(hhmm)
    try:
        day_int = int(day_number) if day_number is not None else 1
    except (TypeError, ValueError):
        day_int = 1
    day_offset = max(0, day_int - 1)
    if parsed_time is None:
        return None, day_offset
    target_date = service_date + timedelta(days=day_offset)
    return datetime.combine(target_date, parsed_time, tzinfo=IST), day_offset


def _map_status(raw_status: str | None, delay_minutes: int | None, exceptions: Any) -> TrainStatus:
    if isinstance(exceptions, list):
        for exc in exceptions:
            text = str(exc).lower()
            if "cancel" in text:
                return TrainStatus.CANCELLED
    normalized = (raw_status or "").strip().upper()
    if "CANCEL" in normalized:
        return TrainStatus.CANCELLED
    if delay_minutes is not None:
        if delay_minutes > 0 or "DELAY" in normalized or "LATE" in normalized:
            return TrainStatus.DELAYED
        if normalized in {"RUNNING", "ON_TIME", "ONTIME", "RIGHT_TIME", "ARRIVED", "DEPARTED"}:
            return TrainStatus.ON_TIME
    if normalized in {"UNKNOWN", ""}:
        return TrainStatus.UNKNOWN
    if normalized in {"NOT_STARTED", "NOT-STARTED"}:
        return TrainStatus.ON_TIME if delay_minutes == 0 else TrainStatus.UNKNOWN
    return TrainStatus.ON_TIME if delay_minutes == 0 else TrainStatus.UNKNOWN


class RailRadarProvider(TrainDataProvider):
    """Live railway schedule and running-status provider backed by RailRadar."""

    name = "RailRadar Live Provider"
    data_source = DataSource.RAILRADAR.value
    is_live = True

    def __init__(
        self,
        db: Session,
        *,
        client: RailRadarClient | None = None,
        quota_manager: RailRadarQuotaManager | None = None,
        fallback_to_mock: bool | None = None,
    ) -> None:
        self.db = db
        self.quota = quota_manager or get_shared_quota_manager()
        self.fallback_to_mock = (
            settings.railradar_fallback_to_mock
            if fallback_to_mock is None
            else fallback_to_mock
        )
        self._mock = MockTrainDataProvider(db)
        if client is not None:
            self.client = client
        else:
            api_key = settings.railradar_api_key or settings.train_data_api_key or ""
            if not api_key.strip():
                raise RailRadarConfigError(
                    "TRAIN_DATA_PROVIDER=railradar requires RAILRADAR_API_KEY to be set."
                )
            self.client = RailRadarClient(
                api_key=api_key,
                base_url=settings.railradar_base_url,
                timeout_seconds=settings.railradar_timeout_seconds,
                quota_manager=self.quota,
            )

    # ------------------------------------------------------------------ health
    def health(self) -> ProviderHealth:
        now = datetime.now(UTC)
        snap = self.quota.snapshot(now=now)
        status = "degraded" if snap["monthly_exhausted"] else "healthy"
        last_update_raw = snap.get("last_successful_provider_update_at")
        last_data_at = None
        if isinstance(last_update_raw, str):
            try:
                last_data_at = datetime.fromisoformat(last_update_raw)
            except ValueError:
                last_data_at = None
        return ProviderHealth(
            name=self.name,
            status=status,
            data_source=self.data_source,
            is_live=True,
            checked_at=now,
            latency_ms=0.0,
            last_data_at=last_data_at,
            notes=(
                "Live railway data via RailRadar API. Subject to plan rate limits "
                f"({snap['monthly_remaining']}/{snap['monthly_limit']} monthly remaining)."
            ),
            details={"quota": snap, "fallback_to_mock": self.fallback_to_mock},
        )

    # ---------------------------------------------------------------- stations
    def get_station(self, code: str) -> StationInfo | None:
        local = self._mock.get_station(code)
        if local is not None:
            return local
        results = self.search_stations(code, limit=5)
        upper = code.strip().upper()
        return next((item for item in results if item.code == upper), None)

    def search_stations(self, query: str, limit: int = 20) -> list[StationInfo]:
        local = self._mock.search_stations(query, limit=limit)
        if local:
            return local
        if not query.strip():
            return []
        try:
            env = run_sync(self.client.search_stations(query))
        except (RailRadarError, QuotaExhaustedError):
            return []
        items = env.data if isinstance(env.data, list) else env.data.get("stations", [])
        out: list[StationInfo] = []
        for raw in items[:limit]:
            if not isinstance(raw, dict):
                continue
            code = str(raw.get("code") or "").strip().upper()
            name = str(raw.get("name") or "").strip()
            if not code or not name:
                continue
            out.append(
                StationInfo(
                    id=_stable_uuid("station", code),
                    code=code,
                    name=name,
                    city=str(raw.get("city") or name),
                    state=str(raw.get("state") or ""),
                    timezone=str(raw.get("timezone") or "Asia/Kolkata"),
                )
            )
        return out

    # --------------------------------------------------------------- timetable
    def _normalize_schedule(
        self, raw_data: dict[str, Any], train_number: str, service_date: date
    ) -> Timetable | None:
        train_meta = raw_data.get("train") if isinstance(raw_data.get("train"), dict) else raw_data
        raw_num = train_meta.get("number") or train_meta.get("trainNumber") or train_number
        number = str(raw_num).upper()
        name = str(train_meta.get("name") or train_meta.get("trainName") or f"Train {number}")

        source_obj = train_meta.get("source") if isinstance(train_meta.get("source"), dict) else {}
        dest_obj = (
            train_meta.get("destination")
            if isinstance(train_meta.get("destination"), dict)
            else {}
        )
        route = raw_data.get("route")
        if not isinstance(route, list) or not route:
            return None

        local_stations = {
            st.code: st for st in self.db.scalars(select(Station)).all()
        }
        stops: list[TimetableStop] = []
        for idx, raw_stop in enumerate(route, start=1):
            if not isinstance(raw_stop, dict):
                continue
            st_obj = (
                raw_stop.get("station")
                if isinstance(raw_stop.get("station"), dict)
                else raw_stop
            )
            code = str(st_obj.get("code") or "").strip().upper()
            st_name = str(st_obj.get("name") or code).strip()
            if not code:
                continue

            local_st = local_stations.get(code)
            station_info = (
                StationInfo(
                    id=local_st.id,
                    code=local_st.code,
                    name=local_st.name,
                    city=local_st.city,
                    state=local_st.state,
                    timezone=local_st.timezone,
                    latitude=local_st.latitude,
                    longitude=local_st.longitude,
                    platform_count=local_st.platform_count,
                )
                if local_st is not None
                else StationInfo(
                    id=_stable_uuid("station", code),
                    code=code,
                    name=st_name,
                    city=st_name,
                    state="",
                    timezone="Asia/Kolkata",
                )
            )

            sched_arr, arr_offset = _combine_service_dt(
                service_date, raw_stop.get("arrivalDay"), raw_stop.get("arrival")
            )
            sched_dep, dep_offset = _combine_service_dt(
                service_date, raw_stop.get("departureDay"), raw_stop.get("departure")
            )
            platform_raw = raw_stop.get("platform")
            platform = str(platform_raw).strip() if platform_raw not in (None, "") else None
            seq = int(raw_stop.get("sequence") or idx)
            dist_raw = (
                raw_stop.get("distanceKm")
                if raw_stop.get("distanceKm") is not None
                else raw_stop.get("distance")
            )
            dist = float(dist_raw) if isinstance(dist_raw, (int, float)) else None
            is_halt = bool(raw_stop.get("isHalt", True))

            stops.append(
                TimetableStop(
                    station=station_info,
                    sequence=seq,
                    scheduled_arrival=sched_arr,
                    scheduled_departure=sched_dep,
                    platform=platform,
                    day_offset=dep_offset if sched_dep is not None else arr_offset,
                    distance_km=dist,
                    arrival_day_offset=arr_offset if sched_arr is not None else None,
                    departure_day_offset=dep_offset if sched_dep is not None else None,
                    is_halt=is_halt,
                )
            )

        if not stops:
            return None

        source_code = str(source_obj.get("code") or stops[0].station.code).upper()
        destination_code = str(dest_obj.get("code") or stops[-1].station.code).upper()

        return Timetable(
            train_id=_stable_uuid("train", number),
            train_number=number,
            train_name=name,
            operator="Indian Railways (RailRadar)",
            service_date=service_date,
            source_code=source_code,
            destination_code=destination_code,
            stops=tuple(stops),
            data_source=self.data_source,
            is_live=True,
        )

    def get_timetable(self, train_number: str, service_date: date) -> Timetable | None:
        number = train_number.strip().upper()
        now = datetime.now(UTC)
        cached_raw = self.quota.get_cached_schedule(number, now=now)
        if isinstance(cached_raw, dict):
            return self._normalize_schedule(cached_raw, number, service_date)

        inflight_key = f"schedule:{number}"
        is_leader, event = self.quota.acquire_inflight(inflight_key)
        if not is_leader:
            event.wait(timeout=self.client.timeout_seconds + 2.0)
            cached_raw = self.quota.get_cached_schedule(number, now=datetime.now(UTC))
            if isinstance(cached_raw, dict):
                return self._normalize_schedule(cached_raw, number, service_date)
            return None

        try:
            env = run_sync(self.client.get_train_schedule(number))
            if isinstance(env.data, dict):
                self.quota.set_cached_schedule(number, env.data, now=now)
                return self._normalize_schedule(env.data, number, service_date)
            return None
        except RailRadarNotFoundError:
            return None
        except RailRadarAuthError:
            raise
        except (RailRadarError, QuotaExhaustedError) as exc:
            logger.warning(
                "railradar_schedule_unavailable",
                extra={"train_number": number, "reason": type(exc).__name__},
            )
            if self.fallback_to_mock:
                return self._mock.get_timetable(number, service_date)
            return None
        finally:
            self.quota.release_inflight(inflight_key, event)

    # -------------------------------------------------------- search_services
    def search_services(
        self,
        origin_code: str,
        destination_code: str,
        *,
        earliest_departure: datetime,
        latest_departure: datetime,
        exclude_train_numbers: set[str] | None = None,
        limit: int = 10,
    ) -> list[Timetable]:
        excluded = {num.upper() for num in (exclude_train_numbers or set())}
        try:
            env = run_sync(self.client.trains_between(origin_code, destination_code))
        except (RailRadarError, QuotaExhaustedError):
            if self.fallback_to_mock:
                return self._mock.search_services(
                    origin_code,
                    destination_code,
                    earliest_departure=earliest_departure,
                    latest_departure=latest_departure,
                    exclude_train_numbers=exclude_train_numbers,
                    limit=limit,
                )
            return []

        raw_list = env.data if isinstance(env.data, list) else env.data.get("trains", [])
        results: list[Timetable] = []
        service_date = earliest_departure.astimezone(IST).date()
        for item in raw_list:
            if not isinstance(item, dict):
                continue
            num = str(item.get("number") or item.get("trainNumber") or "").strip().upper()
            if not num or num in excluded:
                continue
            timetable = self.get_timetable(num, service_date)
            if timetable is None:
                continue
            origin_stop = timetable.stop_for(origin_code)
            dest_stop = timetable.stop_for(destination_code)
            if (
                origin_stop is None
                or dest_stop is None
                or origin_stop.sequence >= dest_stop.sequence
                or origin_stop.scheduled_departure is None
            ):
                continue
            if earliest_departure <= origin_stop.scheduled_departure <= latest_departure:
                results.append(timetable)
                if len(results) >= limit:
                    break
        return results

    # --------------------------------------------------------- running status
    def _normalize_live(
        self,
        raw_data: dict[str, Any],
        meta: dict[str, Any],
        train_number: str,
        service_date: date,
        fetched_at: datetime,
    ) -> RunningStatus:
        raw_delay = raw_data.get("runningDelayMinutes")
        if raw_delay is None:
            raw_delay = raw_data.get("delayMinutes")
        delay_minutes = int(raw_delay) if isinstance(raw_delay, (int, float)) else None

        exceptions = raw_data.get("exceptions")
        status_enum = _map_status(raw_data.get("status"), delay_minutes, exceptions)

        loc = raw_data.get("currentLocation")
        loc_dict = loc if isinstance(loc, dict) else {}
        loc_code = (
            str(loc).strip().upper()
            if isinstance(loc, str) and loc.strip()
            else None
        )
        # ``meta.timestamp`` is the provider response/fetch time. It is not proof
        # that the underlying train telemetry was refreshed at that time.
        source_updated_at = (
            _parse_iso_datetime(loc_dict.get("updatedAt"))
            or _parse_iso_datetime(loc_dict.get("lastUpdatedAt"))
            or _parse_iso_datetime(raw_data.get("lastUpdatedAt"))
            or _parse_iso_datetime(raw_data.get("lastUpdated"))
            or _parse_iso_datetime(raw_data.get("updatedAt"))
        )

        # Never treat fetch time as proof that underlying train telemetry is fresh.
        if source_updated_at is None:
            status_enum = (
                TrainStatus.CANCELLED
                if status_enum is TrainStatus.CANCELLED
                else TrainStatus.UNKNOWN
            )
            captured_at = fetched_at - timedelta(seconds=settings.risk_stale_data_seconds + 1)
        else:
            captured_at = source_updated_at

        last_halt = raw_data.get("lastHalt") if isinstance(raw_data.get("lastHalt"), dict) else {}
        next_halt = raw_data.get("nextHalt") if isinstance(raw_data.get("nextHalt"), dict) else {}
        raw_current_code = (
            loc_dict.get("stationCode")
            or loc_dict.get("code")
            or last_halt.get("stationCode")
            or last_halt.get("code")
            or loc_code
        )
        current_station = str(raw_current_code).strip().upper() if raw_current_code else None
        raw_current_name = (
            loc_dict.get("stationName")
            or loc_dict.get("name")
            or last_halt.get("stationName")
            or last_halt.get("name")
        )
        current_station_name = (
            str(raw_current_name).strip() if raw_current_name not in (None, "") else None
        )
        next_station_value = next_halt.get("station")
        raw_next_code = (
            next_halt.get("stationCode")
            or next_halt.get("code")
            or (next_station_value if not isinstance(next_station_value, dict) else None)
        )
        if not raw_next_code and isinstance(next_halt.get("station"), dict):
            raw_next_code = next_halt["station"].get("code")
        next_station = str(raw_next_code).strip().upper() if raw_next_code else None
        raw_next_name = (
            next_halt.get("stationName")
            or next_halt.get("name")
            or (
                next_halt["station"].get("name")
                if isinstance(next_halt.get("station"), dict)
                else None
            )
        )
        next_station_name = (
            str(raw_next_name).strip() if raw_next_name not in (None, "") else None
        )

        stop_platforms: dict[str, str] = {}
        stop_delays: dict[str, int] = {}
        stop_expected: dict[str, datetime] = {}
        stop_actual: dict[str, datetime] = {}
        if isinstance(raw_data.get("route"), list):
            for stop in raw_data["route"]:
                if not isinstance(stop, dict):
                    continue
                code = str(stop.get("stationCode") or stop.get("code") or "").strip().upper()
                if not code:
                    continue
                if isinstance(stop.get("delayMinutes"), (int, float)):
                    stop_delays[code] = int(stop["delayMinutes"])
                if stop.get("platform") not in (None, ""):
                    stop_platforms[code] = str(stop["platform"]).strip()
                exp = _parse_iso_datetime(stop.get("expectedArrival"))
                if exp is not None:
                    stop_expected[code] = exp
                act = _parse_iso_datetime(stop.get("actualArrival"))
                if act is not None:
                    stop_actual[code] = act

        next_expected = _parse_iso_datetime(next_halt.get("expectedArrival"))
        next_actual = _parse_iso_datetime(next_halt.get("actualArrival"))
        next_platform = (
            str(next_halt["platform"]).strip()
            if next_halt.get("platform") not in (None, "")
            else None
        )
        if next_station and next_expected and next_station not in stop_expected:
            stop_expected[next_station] = next_expected
        if next_station and next_actual and next_station not in stop_actual:
            stop_actual[next_station] = next_actual
        if next_station and next_platform and next_station not in stop_platforms:
            stop_platforms[next_station] = next_platform

        trace_id = str(meta["traceId"]) if meta.get("traceId") else None
        confidence = 0.88 if status_enum is not TrainStatus.UNKNOWN else 0.25
        actual_arrival = next_actual or (
            stop_actual.get(next_station) if next_station else None
        )

        return RunningStatus(
            train_number=train_number,
            service_date=service_date,
            status=status_enum,
            delay_minutes=delay_minutes,
            captured_at=captured_at,
            confidence=confidence,
            data_source=self.data_source,
            is_live=True,
            stale_after_seconds=settings.risk_stale_data_seconds,
            current_station_code=current_station,
            current_station_name=current_station_name,
            next_station_code=next_station,
            next_station_name=next_station_name,
            note=(
                "Live running status from RailRadar."
                if source_updated_at is not None
                else "Live response had no source update time; telemetry freshness is unverified."
            ),
            fetched_at=fetched_at,
            source_updated_at=source_updated_at,
            provider_trace_id=trace_id,
            expected_arrival=next_expected,
            actual_arrival=actual_arrival,
            platform=next_platform,
            stop_delays=stop_delays,
            stop_platforms=stop_platforms,
            stop_expected_arrivals=stop_expected,
            stop_actual_arrivals=stop_actual,
        )

    def get_running_status(
        self, train_number: str, service_date: date, *, now: datetime | None = None
    ) -> RunningStatus | None:
        number = train_number.strip().upper()
        now = now or datetime.now(UTC)

        cached = self.quota.get_cached_live(number, service_date, now=now)
        if isinstance(cached, RunningStatus):
            return cached

        inflight_key = f"live:{number}:{service_date.isoformat()}"
        is_leader, event = self.quota.acquire_inflight(inflight_key)
        if not is_leader:
            event.wait(timeout=self.client.timeout_seconds + 2.0)
            cached = self.quota.get_cached_live(number, service_date, now=datetime.now(UTC))
            if isinstance(cached, RunningStatus):
                return cached
            retained = self.quota.get_last_known_live(number, service_date)
            return retained if isinstance(retained, RunningStatus) else None

        try:
            env = run_sync(self.client.get_train_live(number, service_date))
            if not isinstance(env.data, dict):
                return None
            status = self._normalize_live(env.data, env.meta, number, service_date, now)
            self.quota.set_cached_live(number, service_date, status, now=now)
            return status
        except RailRadarAuthError:
            raise
        except (RailRadarError, QuotaExhaustedError) as exc:
            logger.warning(
                "railradar_live_unavailable",
                extra={
                    "train_number": number,
                    "service_date": service_date.isoformat(),
                    "reason": type(exc).__name__,
                },
            )
            retained = self.quota.get_last_known_live(number, service_date)
            if isinstance(retained, RunningStatus):
                return retained
            if self.fallback_to_mock:
                return self._mock.get_running_status(number, service_date, now=now)
            return None
        finally:
            self.quota.release_inflight(inflight_key, event)

    # ------------------------------------------------------- transfer estimate
    def get_transfer_estimate(
        self,
        station_code: str,
        from_platform: str | None,
        to_platform: str | None,
    ) -> TransferEstimate:
        # The demo station catalogue uses fictional walk times, even for real codes.
        demo = self.db.scalar(select(Station.is_demo).where(Station.code == station_code.upper()))
        if demo:
            return TransferEstimate(
                minutes=None,
                source="unverified_station",
                from_platform=from_platform,
                to_platform=to_platform,
                platforms_known=bool(from_platform and to_platform),
                note="Only simulated transfer times exist for this station.",
            )
        return self._mock.get_transfer_estimate(station_code, from_platform, to_platform)
