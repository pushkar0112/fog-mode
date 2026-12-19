from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

SUPPORTED_LANGUAGE_CODES = ("en", "hi", "te")


class CompanionHistoryItem(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=800)


class CompanionMessageRequest(BaseModel):
    message: str = Field(min_length=1, max_length=1200)
    journey_id: UUID | None = None
    language: str = "en"
    history: list[CompanionHistoryItem] = Field(default_factory=list, max_length=6)

    @field_validator("language")
    @classmethod
    def normalize_language(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if cleaned not in SUPPORTED_LANGUAGE_CODES:
            raise ValueError(
                f"Unsupported language. Supported languages: {', '.join(SUPPORTED_LANGUAGE_CODES)}."
            )
        return cleaned

    @field_validator("message")
    @classmethod
    def clean_message(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Message must not be empty.")
        return cleaned


class CompanionActionOut(BaseModel):
    type: Literal["open_boarding", "highlight_coach", "highlight_seat", "replan"]
    label: str
    leg_id: UUID | None = None
    coach: str | None = None
    berth_number: int | None = None
    analysis_id: UUID | None = None
    alternative_id: UUID | None = None
    train_number: str | None = None
    requires_confirmation: bool = False


class CompanionToolCallOut(BaseModel):
    name: str
    ok: bool
    summary: str


class CompanionReplyOut(BaseModel):
    provider: Literal["bedrock", "deterministic"]
    provider_label: str
    is_generative: bool
    fallback_active: bool = False
    fallback_reason: str | None = None
    language: str
    intent: str
    reply: str
    actions: list[CompanionActionOut] = Field(default_factory=list)
    tool_calls: list[CompanionToolCallOut] = Field(default_factory=list)
    data_as_of: datetime | None = None
    journey_id: UUID | None = None
    disclaimer: str
    suggestions: list[str] = Field(default_factory=list)


class CompanionLanguageOut(BaseModel):
    code: str
    name: str
    native_name: str


class CompanionMetaOut(BaseModel):
    provider_configured: str
    generative_available: bool
    provider_label: str
    languages: list[CompanionLanguageOut]
    quick_prompts: dict[str, list[str]]
    voice_supported: bool = False
    ticket_disclaimer: str
    limits: dict
    disclaimer: str
