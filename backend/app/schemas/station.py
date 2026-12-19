from __future__ import annotations

from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class StationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    code: str
    name: str
    city: str
    state: str
    timezone: str
    latitude: float | None = None
    longitude: float | None = None
    platform_count: int | None = None
    minimum_transfer_minutes: int | None = None
    default_transfer_minutes: int | None = None
    is_demo: bool = True


class StationBrief(BaseModel):
    code: str
    name: str
    city: str


class StationListOut(BaseModel):
    items: list[StationOut]
    total: int


class ScheduledTransfer(BaseModel):
    walk: float | None
    source: str
    boarding: int
    safety: int
    required: float | None


class TrainOptionOut(BaseModel):
    train_id: UUID
    train_number: str
    train_name: str
    operator: str
    from_station: StationBrief
    to_station: StationBrief
    service_date: date
    departure: datetime
    arrival: datetime
    duration_minutes: int
    from_platform: str | None = None
    to_platform: str | None = None
    data_source: str
    is_live: bool
    transfer: ScheduledTransfer | None = None


class TrainOptionListOut(BaseModel):
    items: list[TrainOptionOut]
    total: int
    query: dict[str, str | None] = Field(default_factory=dict)
