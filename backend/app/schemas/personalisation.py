from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

ProfileTypeLiteral = Literal[
    "individual",
    "family_with_children",
    "elderly_companion",
    "heavy_luggage",
    "reduced_mobility",
    "wheelchair_assistance",
    "custom",
]


class TransferProfileBase(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    profile_type: ProfileTypeLiteral = "individual"
    walking_minutes: int | None = Field(default=None, ge=0, le=180)
    boarding_allowance_minutes: int | None = Field(default=None, ge=0, le=60)
    safety_buffer_minutes: int | None = Field(default=None, ge=0, le=60)
    has_children: bool = False
    travelling_with_elderly: bool = False
    heavy_luggage: bool = False
    reduced_mobility: bool = False
    wheelchair_assistance: bool = False
    is_default: bool = False
    notes: str | None = Field(default=None, max_length=500)

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Profile name cannot be empty.")
        return cleaned

    @field_validator("notes")
    @classmethod
    def clean_notes(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class TransferProfileCreate(TransferProfileBase):
    pass


class TransferProfileUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    profile_type: ProfileTypeLiteral | None = None
    walking_minutes: int | None = Field(default=None, ge=0, le=180)
    boarding_allowance_minutes: int | None = Field(default=None, ge=0, le=60)
    safety_buffer_minutes: int | None = Field(default=None, ge=0, le=60)
    has_children: bool | None = None
    travelling_with_elderly: bool | None = None
    heavy_luggage: bool | None = None
    reduced_mobility: bool | None = None
    wheelchair_assistance: bool | None = None
    is_default: bool | None = None
    notes: str | None = Field(default=None, max_length=500)

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Profile name cannot be empty.")
        return cleaned

    @field_validator("notes")
    @classmethod
    def clean_notes(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None

    @model_validator(mode="after")
    def reject_null_for_non_nullable(self) -> TransferProfileUpdate:
        non_nullable = {
            "name",
            "profile_type",
            "has_children",
            "travelling_with_elderly",
            "heavy_luggage",
            "reduced_mobility",
            "wheelchair_assistance",
            "is_default",
        }
        for field in non_nullable:
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        return self


class TransferProfileOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    profile_type: str
    walking_minutes: int | None = None
    boarding_allowance_minutes: int | None = None
    safety_buffer_minutes: int | None = None
    has_children: bool
    travelling_with_elderly: bool
    heavy_luggage: bool
    reduced_mobility: bool
    wheelchair_assistance: bool
    is_default: bool
    notes: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class TransferProfileListOut(BaseModel):
    items: list[TransferProfileOut]
    total: int


class JourneyProfileAssign(BaseModel):
    profile_id: UUID | None = None


class ComparePassengerProfile(BaseModel):
    label: str = Field(min_length=1, max_length=60)
    profile_type: ProfileTypeLiteral = "individual"
    walking_minutes: int = Field(ge=0, le=180)
    boarding_allowance_minutes: int = Field(default=10, ge=0, le=60)
    safety_buffer_minutes: int = Field(default=8, ge=0, le=60)
    has_children: bool = False
    travelling_with_elderly: bool = False
    heavy_luggage: bool = False
    reduced_mobility: bool = False
    wheelchair_assistance: bool = False
    notes: str | None = Field(default=None, max_length=300)


class CompareConnectionsRequest(BaseModel):
    """Compare personalised outcomes for the same train, timetable and delay."""

    first_train_number: str = Field(default="FM1001", min_length=1, max_length=20)
    connecting_train_number: str = Field(default="FM2001", min_length=1, max_length=20)
    interchange_station_code: str = Field(default="MAS", max_length=10)
    interchange_station_name: str = Field(default="MGR Chennai Central", max_length=160)
    first_train_scheduled_arrival: datetime
    first_delay_minutes: int = Field(default=45, ge=0, le=1440)
    connecting_scheduled_departure: datetime
    connecting_delay_minutes: int = Field(default=0, ge=0, le=1440)
    data_captured_at: datetime | None = None
    data_source: str = Field(default="simulated", max_length=20)
    is_live: bool = False
    provider_confidence: float | None = Field(default=0.9, ge=0, le=1)
    from_platform: str | None = Field(default=None, max_length=10)
    to_platform: str | None = Field(default=None, max_length=10)
    passengers: list[ComparePassengerProfile] = Field(min_length=2, max_length=5)

    @field_validator(
        "first_train_scheduled_arrival",
        "connecting_scheduled_departure",
        "data_captured_at",
    )
    @classmethod
    def ensure_timezone(cls, value: datetime | None) -> datetime | None:
        if value is not None and (value.tzinfo is None or value.utcoffset() is None):
            raise ValueError("datetime values must include a timezone offset")
        return value

    @model_validator(mode="after")
    def validate_times(self) -> CompareConnectionsRequest:
        if self.connecting_scheduled_departure < self.first_train_scheduled_arrival:
            raise ValueError(
                "connecting departure cannot precede the first train's scheduled arrival"
            )
        return self


class ComparedPassengerOut(BaseModel):
    label: str
    profile_type: str
    walking_requirement_minutes: float | None = None
    boarding_allowance_minutes: float
    safety_buffer_minutes: float
    available_transfer_minutes: float | None = None
    personalised_required_minutes: float | None = None
    remaining_margin_minutes: float | None = None
    additional_delay_tolerance_minutes: float
    delay_tolerance_before_high_risk_minutes: float
    risk_level: str
    risk_score: int
    feasibility: str
    confidence: str
    reasons: list[str]
    recommended_action: str
    personalisation: dict = Field(default_factory=dict)
    breakdown: dict = Field(default_factory=dict)
    thresholds: dict = Field(default_factory=dict)


class CompareConnectionsResponse(BaseModel):
    first_train_number: str
    connecting_train_number: str
    interchange_station_code: str
    interchange_station_name: str
    scheduled_arrival: datetime
    estimated_arrival: datetime
    delay_minutes: int
    connecting_departure: datetime
    available_transfer_minutes: float
    data_source: str
    is_live: bool
    data_captured_at: datetime | None = None
    formula: dict[str, str]
    passengers: list[ComparedPassengerOut]
