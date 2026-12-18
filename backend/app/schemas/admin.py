from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel, Field, field_validator


class OutboxRequeueRequest(BaseModel):
    """Explicit list of failed outbox rows to requeue."""

    outbox_ids: list[UUID] = Field(min_length=1, max_length=100)
    reason: str = Field(min_length=3, max_length=500)

    @field_validator("reason")
    @classmethod
    def validate_reason(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 3:
            raise ValueError("reason must contain at least 3 non-whitespace characters")
        return cleaned

    @field_validator("outbox_ids")
    @classmethod
    def dedupe_outbox_ids(cls, value: list[UUID]) -> list[UUID]:
        return list(dict.fromkeys(value))
