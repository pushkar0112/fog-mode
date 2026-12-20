from __future__ import annotations

from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator

from app.schemas.station import StationBrief
from app.schemas.train import TrainSummaryOut


class AlternativeOut(BaseModel):
    id: UUID
    train: TrainSummaryOut
    from_station: StationBrief
    to_station: StationBrief
    service_date: date
    scheduled_departure: datetime
    scheduled_arrival: datetime
    estimated_departure: datetime | None = None
    estimated_arrival: datetime | None = None
    transfer_buffer_minutes: float | None = None
    walking_requirement_minutes: float | None = None
    boarding_allowance_minutes: float | None = None
    safety_buffer_minutes: float | None = None
    personalised_required_minutes: float | None = None
    waiting_minutes: float | None = None
    additional_transfers: int = 0
    data_basis: str = "timetable_only"
    booking_verification_required: bool = True
    can_replan: bool = False
    feasibility: str
    rank: int
    reason: str
    data_source: str
    is_live: bool
    data_freshness_seconds: float | None = None


class ConnectionAnalysisOut(BaseModel):
    id: UUID
    journey_id: UUID
    from_leg_id: UUID
    to_leg_id: UUID
    from_leg_sequence: int
    to_leg_sequence: int
    interchange: StationBrief
    risk_level: str
    risk_score: int
    feasibility: str
    confidence: str
    connection_buffer_minutes: float | None = None
    available_transfer_minutes: float | None = None
    required_transfer_minutes: float | None = None
    usable_transfer_minutes: float | None = None
    boarding_cutoff_minutes: float
    transfer_minutes: float | None = None
    safety_buffer_minutes: float
    walking_requirement_minutes: float | None = None
    boarding_allowance_minutes: float | None = None
    personalised_required_minutes: float | None = None
    remaining_margin_minutes: float | None = None
    additional_delay_tolerance_minutes: float = 0.0
    delay_tolerance_before_high_risk_minutes: float = 0.0
    personalisation: dict = Field(default_factory=dict)
    data_captured_at: datetime | None = None
    uncertainty_minutes: float
    data_freshness_seconds: float | None = None
    is_data_stale: bool = False
    data_source: str = "simulated"
    is_live: bool = False
    reasons: list[str] = Field(default_factory=list)
    recommended_action: str
    breakdown: dict = Field(default_factory=dict)
    thresholds: dict = Field(default_factory=dict)
    created_at: datetime
    alternatives: list[AlternativeOut] = Field(default_factory=list)


class JourneyRiskOut(BaseModel):
    journey_id: UUID
    journey_name: str
    travel_date: date
    generated_at: datetime
    worst_risk: str
    worst_risk_score: int
    data_source: str
    is_live: bool
    simulated: bool = True
    connections: list[ConnectionAnalysisOut]
    overall_recommendation: str


class AlternativesOut(BaseModel):
    journey_id: UUID
    journey_name: str
    generated_at: datetime
    connections: list[ConnectionAnalysisOut]
    available: bool
    message: str


class AnalyzeConnectionRequest(BaseModel):
    """Ad-hoc, stateless connection analysis for the risk explainer."""

    first_train_number: str = Field(default="FIRST", max_length=20)
    connecting_train_number: str = Field(default="NEXT", max_length=20)
    interchange_station_code: str = Field(default="INT", max_length=10)
    interchange_station_name: str = Field(default="Interchange", max_length=160)
    first_train_scheduled_arrival: datetime
    first_train_estimated_arrival: datetime | None = None
    connecting_scheduled_departure: datetime
    boarding_cutoff_minutes: int | None = Field(default=None, ge=0, le=180)
    platform_transfer_minutes: float | None = Field(default=None, ge=0, le=240)
    safety_buffer_minutes: float | None = Field(default=None, ge=0, le=120)
    from_platform: str | None = Field(default=None, max_length=10)
    to_platform: str | None = Field(default=None, max_length=10)
    transfer_source: str = "manual_estimate"
    data_captured_at: datetime | None = None
    data_source: str = "manual"
    is_live: bool = False
    provider_confidence: float | None = Field(default=None, ge=0, le=1)
    first_train_cancelled: bool = False
    connecting_train_cancelled: bool = False

    @field_validator(
        "first_train_scheduled_arrival",
        "first_train_estimated_arrival",
        "connecting_scheduled_departure",
        "data_captured_at",
    )
    @classmethod
    def ensure_timezone(cls, value: datetime | None) -> datetime | None:
        if value is not None and (value.tzinfo is None or value.utcoffset() is None):
            raise ValueError("datetime values must include a timezone offset")
        return value

    @model_validator(mode="after")
    def validate_times(self) -> AnalyzeConnectionRequest:
        if self.connecting_scheduled_departure < self.first_train_scheduled_arrival:
            raise ValueError(
                "connecting departure cannot precede the first train's scheduled arrival"
            )
        return self


class AnalyzeConnectionResponse(BaseModel):
    risk_level: str
    risk_score: int
    feasibility: str
    confidence: str
    confidence_score: float
    connection_buffer_minutes: float | None = None
    available_transfer_minutes: float | None = None
    required_transfer_minutes: float | None = None
    usable_transfer_minutes: float | None = None
    boarding_cutoff_minutes: float
    transfer_minutes: float | None = None
    safety_buffer_minutes: float
    walking_requirement_minutes: float | None = None
    boarding_allowance_minutes: float | None = None
    personalised_required_minutes: float | None = None
    remaining_margin_minutes: float | None = None
    additional_delay_tolerance_minutes: float = 0.0
    delay_tolerance_before_high_risk_minutes: float = 0.0
    uncertainty_minutes: float
    data_freshness_seconds: float | None = None
    is_data_stale: bool
    reasons: list[str]
    recommended_action: str
    breakdown: dict
    thresholds: dict
