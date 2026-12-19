from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.schemas.journey import JourneyDetailOut
from app.schemas.notification import NotificationOut


class DelaySimulationRequest(BaseModel):
    delay_minutes: int = Field(default=45, ge=0, le=2880)
    train_number: str | None = Field(default=None, max_length=12)
    confidence: float = Field(default=0.9, ge=0, le=1)
    status: Literal["on_time", "delayed", "cancelled"] | None = None
    captured_at: datetime | None = None
    stale_after_seconds: int | None = Field(default=None, ge=1, le=604800)
    note: str | None = Field(default=None, max_length=500)
    stop_delays: dict[str, int] | None = None

    @field_validator("stop_delays")
    @classmethod
    def validate_stop_delays(cls, value: dict[str, int] | None) -> dict[str, int] | None:
        if value is None:
            return None
        if len(value) > 50:
            raise ValueError("stop_delays cannot contain more than 50 stations")
        cleaned: dict[str, int] = {}
        for code, delay in value.items():
            key = code.strip().upper()
            if not key or len(key) > 10:
                raise ValueError(f"Invalid station code in stop_delays: {code!r}")
            if delay < 0 or delay > 2880:
                raise ValueError("stop_delays values must be between 0 and 2880 minutes")
            cleaned[key] = delay
        return cleaned

    @model_validator(mode="after")
    def derive_status(self) -> DelaySimulationRequest:
        if self.status is None:
            self.status = "delayed" if self.delay_minutes > 0 else "on_time"
        if self.captured_at is not None:
            if self.captured_at.tzinfo is None:
                raise ValueError("captured_at must include a timezone offset")
            if self.captured_at > datetime.now(UTC):
                raise ValueError("captured_at cannot be in the future")
        return self


class ScenarioRequest(BaseModel):
    scenario: Literal["A", "B", "C", "D"]


class ScenarioInfo(BaseModel):
    id: str
    label: str
    delay_minutes: int
    expected_risk: str
    description: str


class SimulationResult(BaseModel):
    journey: JourneyDetailOut
    notifications_created: list[NotificationOut]
    scenario: str | None = None
    simulated_at: datetime
    message: str


class DemoJourneyInfo(BaseModel):
    scenario: str
    label: str
    expected_risk: str
    journey_id: str
    journey_name: str
    delay_minutes: int
    current_risk: str


class DemoStatusOut(BaseModel):
    scenarios: list[DemoJourneyInfo]
    provider_note: str
    generated_at: datetime


class RefreshAllOut(BaseModel):
    refreshed_journeys: int
    notifications_created: int
    failures: int = 0
    generated_at: datetime
    message: str
