from __future__ import annotations

from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.station import StationBrief


class TrainSummaryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    number: str
    name: str
    operator: str
    source_station: StationBrief
    destination_station: StationBrief
    runs_on: list[int]
    data_source: str
    is_live: bool = False
    is_demo: bool = True


class TrainOut(TrainSummaryOut):
    created_at: datetime


class TrainListOut(BaseModel):
    items: list[TrainOut]
    total: int


class TimetableStopOut(BaseModel):
    station: StationBrief
    station_timezone: str
    sequence: int
    scheduled_arrival: datetime | None = None
    scheduled_departure: datetime | None = None
    estimated_arrival: datetime | None = None
    estimated_departure: datetime | None = None
    delay_minutes: int | None = None
    platform: str | None = None
    day_offset: int = 0
    distance_km: float | None = None


class TrainDetailOut(BaseModel):
    train: TrainSummaryOut
    stops: list[TimetableStopOut]


class TrainStatusOut(BaseModel):
    train: TrainSummaryOut
    service_date: date
    status: str
    delay_minutes: int | None = None
    captured_at: datetime | None = None
    data_source: str
    is_live: bool
    confidence: float | None = None
    freshness_seconds: float | None = None
    is_stale: bool = False
    stale_after_seconds: int | None = None
    current_station: StationBrief | None = None
    current_station_code: str | None = None
    current_station_name: str | None = None
    next_station: StationBrief | None = None
    next_station_code: str | None = None
    next_station_name: str | None = None
    expected_arrival: datetime | None = None
    actual_arrival: datetime | None = None
    platform: str | None = None
    fetched_at: datetime | None = None
    source_updated_at: datetime | None = None
    note: str | None = None
    simulated: bool = True
    stops: list[TimetableStopOut]
    data_quality: dict = Field(default_factory=dict)


class ProviderHealthOut(BaseModel):
    name: str
    status: str
    data_source: str
    is_live: bool
    checked_at: datetime
    latency_ms: float
    last_data_at: datetime | None = None
    notes: str | None = None
    details: dict = Field(default_factory=dict)
