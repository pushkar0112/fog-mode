from __future__ import annotations

from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, Field

from app.schemas.journey import JourneyDetailOut


class BookingSetRequest(BaseModel):
    travel_class: str = Field(min_length=1, max_length=8)
    coach: str = Field(min_length=1, max_length=8)
    berth_number: int = Field(ge=1, le=64)


class BoardingConfirmRequest(BaseModel):
    confirm: bool = False


class BoardingLegOut(BaseModel):
    leg_id: UUID
    sequence: int
    train_number: str
    train_name: str
    from_station: dict
    to_station: dict
    service_date: date
    scheduled_departure: datetime
    platform_from: str | None = None
    status: str
    booking: dict | None = None
    formation: dict
    supported_classes: list[dict] = Field(default_factory=list)
    supported_coaches: list[str] = Field(default_factory=list)
    layout: dict | None = None
    data_note: str


class BoardingOut(BaseModel):
    journey_id: UUID
    journey_name: str
    travel_date: date
    status: str
    monitoring_state: str
    legs: list[BoardingLegOut] = Field(default_factory=list)
    supported_classes: list[dict] = Field(default_factory=list)
    data_note: str


class BoardingConfirmOut(BaseModel):
    journey: JourneyDetailOut
    boarding: BoardingOut
    notifications_created: int = 0
