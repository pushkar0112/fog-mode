from __future__ import annotations

from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, Field

from app.schemas.connection import ConnectionAnalysisOut
from app.schemas.journey import JourneyDetailOut
from app.schemas.station import StationBrief
from app.schemas.train import TrainSummaryOut


class RescueConnectionOut(BaseModel):
    analysis: ConnectionAnalysisOut
    message: str
    status: str = "needs_rescue"
    provider_available: bool = True


class ActiveReplanOut(BaseModel):
    id: UUID
    journey_id: UUID
    analysis_id: UUID | None = None
    alternative_train: TrainSummaryOut
    from_station: StationBrief
    to_station: StationBrief
    service_date: date
    scheduled_departure: datetime
    scheduled_arrival: datetime
    status: str
    reason: str
    previous_onward: dict = Field(default_factory=dict)
    invalidated_booking: dict = Field(default_factory=dict)
    confirmed_at: datetime
    ticket_disclaimer: str


class RescueStateOut(BaseModel):
    journey_id: UUID
    journey_name: str
    generated_at: datetime
    activated: bool
    headline: str
    summary: str
    monitoring_state: str
    profile: dict | None = None
    requirements_source: str = "none"
    connections: list[RescueConnectionOut] = Field(default_factory=list)
    active_replan: ActiveReplanOut | None = None
    ticket_disclaimer: str
    ticket_disclaimer_short: str = "No seat availability or booking is claimed."
    data_note: str
    rules: list[str] = Field(default_factory=list)


class ReplanRequest(BaseModel):
    analysis_id: UUID
    alternative_id: UUID
    confirm: bool = False


class ReplanResponseOut(BaseModel):
    journey: JourneyDetailOut
    replan: ActiveReplanOut
    notifications_created: int = 0
    ticket_disclaimer: str
