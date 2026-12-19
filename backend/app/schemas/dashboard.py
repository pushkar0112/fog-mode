from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.journey import JourneySummaryOut
from app.schemas.notification import NotificationOut
from app.schemas.train import ProviderHealthOut


class RiskCounts(BaseModel):
    safe: int = 0
    caution: int = 0
    high_risk: int = 0
    missed: int = 0
    unknown: int = 0


class DashboardSummaryOut(BaseModel):
    user: dict
    active_journeys: list[JourneySummaryOut]
    counts: RiskCounts
    unread_notifications: int
    recent_notifications: list[NotificationOut]
    provider: ProviderHealthOut
    generated_at: datetime
    simulated: bool = True
    next_departure: dict | None = None
    recommended_actions: list[str] = Field(default_factory=list)


class UserSettingsOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: str
    full_name: str
    is_demo: bool
    email_notifications: bool
    sms_notifications: bool
    push_notifications: bool
    delay_alerts: bool
    risk_alerts: bool
    alternative_alerts: bool
    stale_data_alerts: bool
    safety_buffer_minutes: int
    quiet_hours_start: str | None = None
    quiet_hours_end: str | None = None


class UserSettingsUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=120)
    email_notifications: bool | None = None
    sms_notifications: bool | None = None
    push_notifications: bool | None = None
    delay_alerts: bool | None = None
    risk_alerts: bool | None = None
    alternative_alerts: bool | None = None
    stale_data_alerts: bool | None = None
    safety_buffer_minutes: int | None = Field(default=None, ge=0, le=60)
    quiet_hours_start: str | None = Field(default=None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    quiet_hours_end: str | None = Field(default=None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")

    @field_validator("quiet_hours_start", "quiet_hours_end", mode="before")
    @classmethod
    def empty_to_none(cls, value):
        return value or None

    @model_validator(mode="after")
    def reject_null_for_required_fields(self) -> UserSettingsUpdate:
        non_nullable = {
            "full_name",
            "email_notifications",
            "sms_notifications",
            "push_notifications",
            "delay_alerts",
            "risk_alerts",
            "alternative_alerts",
            "stale_data_alerts",
            "safety_buffer_minutes",
        }
        for field in non_nullable:
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        return self
