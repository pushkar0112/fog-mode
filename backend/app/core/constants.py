"""Shared domain enums and constants."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from zoneinfo import ZoneInfo

# Demo/passenger-facing timezone used throughout the UI.
IST = ZoneInfo("Asia/Kolkata")


def format_ist_time(value: datetime) -> str:
    return value.astimezone(IST).strftime("%H:%M")


def format_ist_date(value: datetime) -> str:
    return value.astimezone(IST).strftime("%d %b")


class RiskLevel(StrEnum):
    SAFE = "safe"
    CAUTION = "caution"
    HIGH_RISK = "high_risk"
    MISSED = "missed"
    UNKNOWN = "unknown"


class Feasibility(StrEnum):
    FEASIBLE = "feasible"
    MARGINAL = "marginal"
    INFEASIBLE = "infeasible"
    UNKNOWN = "unknown"


class Confidence(StrEnum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class DataSource(StrEnum):
    SIMULATED = "simulated"
    LIVE = "live"
    RAILRADAR = "railradar"


class NotificationType(StrEnum):
    DELAY = "delay"
    RISK_CHANGE = "risk_change"
    ALTERNATIVE = "alternative"
    STALE_DATA = "stale_data"
    JOURNEY = "journey"


class NotificationSeverity(StrEnum):
    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"


class TrainStatus(StrEnum):
    ON_TIME = "on_time"
    DELAYED = "delayed"
    CANCELLED = "cancelled"
    UNKNOWN = "unknown"


class JourneyStatus(StrEnum):
    ACTIVE = "active"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class UserRole(StrEnum):
    PASSENGER = "passenger"
    ADMIN = "admin"


class ProfileType(StrEnum):
    INDIVIDUAL = "individual"
    FAMILY_WITH_CHILDREN = "family_with_children"
    ELDERLY_COMPANION = "elderly_companion"
    HEAVY_LUGGAGE = "heavy_luggage"
    REDUCED_MOBILITY = "reduced_mobility"
    WHEELCHAIR_ASSISTANCE = "wheelchair_assistance"
    CUSTOM = "custom"


PROFILE_TYPES: tuple[str, ...] = tuple(item.value for item in ProfileType)


class MonitoringState(StrEnum):
    NOT_MONITORED = "not_monitored"
    ACTIVE = "active"
    PAUSED = "paused"
    COMPLETED = "completed"
    DISRUPTED = "disrupted"


# Risk ordering used for "worst risk" aggregation and transition checks.
RISK_SEVERITY: dict[str, int] = {
    RiskLevel.SAFE: 0,
    RiskLevel.UNKNOWN: 1,
    RiskLevel.CAUTION: 2,
    RiskLevel.HIGH_RISK: 3,
    RiskLevel.MISSED: 4,
}
