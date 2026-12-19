from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class NotificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    type: str
    severity: str
    title: str
    message: str
    journey_id: UUID | None = None
    analysis_id: UUID | None = None
    payload: dict = Field(default_factory=dict)
    created_at: datetime
    read_at: datetime | None = None


class NotificationListOut(BaseModel):
    items: list[NotificationOut]
    total: int
    unread: int


class MarkReadOut(BaseModel):
    id: UUID
    read_at: datetime
    already_read: bool = False
