from __future__ import annotations

from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator

from app.schemas.connection import ConnectionAnalysisOut
from app.schemas.station import StationBrief
from app.schemas.train import TrainSummaryOut


class JourneyLegCreate(BaseModel):
    train_number: str = Field(min_length=2, max_length=12)
    from_station_code: str = Field(min_length=2, max_length=10)
    to_station_code: str = Field(min_length=2, max_length=10)

    @field_validator("train_number", "from_station_code", "to_station_code")
    @classmethod
    def uppercase(cls, value: str) -> str:
        return value.strip().upper()


class JourneyCreate(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    travel_date: date
    legs: list[JourneyLegCreate] = Field(min_length=1, max_length=4)
    notes: str | None = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def validate_legs(self) -> JourneyCreate:
        if not self.legs:
            raise ValueError("At least one leg is required.")
        for leg in self.legs:
            if leg.from_station_code == leg.to_station_code:
                raise ValueError("A leg's origin and destination must differ.")
        for previous, current in zip(self.legs, self.legs[1:], strict=False):
            if previous.to_station_code != current.from_station_code:
                raise ValueError(
                    f"Legs must connect: {previous.to_station_code} does not match "
                    f"{current.from_station_code}."
                )
            if previous.train_number == current.train_number:
                raise ValueError("Consecutive legs cannot use the same train.")
        return self


class JourneyUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=160)
    travel_date: date | None = None
    status: str | None = None
    notes: str | None = Field(default=None, max_length=1000)
    legs: list[JourneyLegCreate] | None = Field(default=None, min_length=1, max_length=4)

    @field_validator("status")
    @classmethod
    def validate_status(cls, value: str | None) -> str | None:
        if value is not None and value not in {"active", "completed", "cancelled"}:
            raise ValueError("status must be active, completed, or cancelled")
        return value


class JourneyLegOut(BaseModel):
    id: UUID
    sequence: int
    train: TrainSummaryOut
    from_station: StationBrief
    to_station: StationBrief
    service_date: date
    scheduled_departure: datetime
    scheduled_arrival: datetime
    estimated_departure: datetime | None = None
    estimated_arrival: datetime | None = None
    delay_minutes: int | None = None
    status: str
    platform_from: str | None = None
    platform_to: str | None = None
    data_source: str
    is_live: bool
    data_captured_at: datetime | None = None
    confidence: float | None = None
    freshness_seconds: float | None = None
    is_stale: bool = False
    note: str | None = None


class JourneySummaryOut(BaseModel):
    id: UUID
    name: str
    travel_date: date
    status: str
    created_at: datetime
    updated_at: datetime | None = None
    leg_count: int
    connection_count: int
    route_label: str
    departure_time: datetime | None = None
    arrival_time: datetime | None = None
    delay_minutes: int
    worst_risk: str
    worst_risk_score: int
    worst_risk_label: str
    simulated: bool = True
    legs: list[JourneyLegOut] = Field(default_factory=list)


class JourneyDetailOut(JourneySummaryOut):
    notes: str | None = None
    connections: list[ConnectionAnalysisOut] = Field(default_factory=list)
    provider_note: str = (
        "All train information is simulated demonstration data, not live railway data."
    )
    last_refreshed_at: datetime | None = None


class JourneyListOut(BaseModel):
    items: list[JourneySummaryOut]
    total: int


class JourneyCreateOut(BaseModel):
    journey: JourneyDetailOut
    notifications_created: int = 0
