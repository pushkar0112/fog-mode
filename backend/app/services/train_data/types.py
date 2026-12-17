"""Provider-independent train-data value objects."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

from app.core.constants import DataSource, TrainStatus


@dataclass(frozen=True)
class StationInfo:
    id: uuid.UUID
    code: str
    name: str
    city: str
    state: str
    timezone: str
    latitude: float | None = None
    longitude: float | None = None
    platform_count: int | None = None


@dataclass(frozen=True)
class TimetableStop:
    station: StationInfo
    sequence: int
    scheduled_arrival: datetime | None
    scheduled_departure: datetime | None
    platform: str | None
    day_offset: int
    distance_km: float | None
    arrival_day_offset: int | None = None
    departure_day_offset: int | None = None
    is_halt: bool = True


@dataclass(frozen=True)
class Timetable:
    train_id: uuid.UUID
    train_number: str
    train_name: str
    operator: str
    service_date: date
    source_code: str
    destination_code: str
    stops: tuple[TimetableStop, ...]
    data_source: str = DataSource.SIMULATED.value
    is_live: bool = False

    def stop_for(self, station_code: str) -> TimetableStop | None:
        code = station_code.upper()
        return next((stop for stop in self.stops if stop.station.code == code), None)


@dataclass(frozen=True)
class RunningStatus:
    train_number: str
    service_date: date
    status: TrainStatus
    delay_minutes: int | None
    captured_at: datetime
    confidence: float
    data_source: str
    is_live: bool
    stale_after_seconds: int
    current_station_code: str | None = None
    current_station_name: str | None = None
    next_station_code: str | None = None
    next_station_name: str | None = None
    note: str | None = None
    stop_delays: dict[str, int] = field(default_factory=dict)
    fetched_at: datetime | None = None
    source_updated_at: datetime | None = None
    provider_trace_id: str | None = None
    expected_arrival: datetime | None = None
    actual_arrival: datetime | None = None
    platform: str | None = None
    stop_platforms: dict[str, str] = field(default_factory=dict)
    stop_expected_arrivals: dict[str, datetime] = field(default_factory=dict)
    stop_actual_arrivals: dict[str, datetime] = field(default_factory=dict)

    def freshness_seconds(self, now: datetime) -> float:
        return max(0.0, (now - self.captured_at).total_seconds())

    def is_stale(self, now: datetime) -> bool:
        return self.freshness_seconds(now) > self.stale_after_seconds

    def delay_for_station(self, station_code: str) -> int:
        default = int(self.delay_minutes) if self.delay_minutes is not None else 0
        return int(self.stop_delays.get(station_code.upper(), default))


@dataclass(frozen=True)
class TransferEstimate:
    minutes: float | None
    source: str
    from_platform: str | None = None
    to_platform: str | None = None
    platforms_known: bool = False
    note: str | None = None


@dataclass(frozen=True)
class ProviderHealth:
    name: str
    status: str
    data_source: str
    is_live: bool
    checked_at: datetime
    latency_ms: float
    last_data_at: datetime | None = None
    notes: str | None = None
    details: dict[str, Any] = field(default_factory=dict)
