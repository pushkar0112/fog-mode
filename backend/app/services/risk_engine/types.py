"""Risk engine value objects (independent of HTTP and database layers)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from app.core.constants import Confidence, DataSource, Feasibility, RiskLevel


@dataclass(frozen=True)
class RiskThresholds:
    """Configurable assumptions. Every value is surfaced in the breakdown."""

    caution_buffer_minutes: float = 20.0
    high_risk_buffer_minutes: float = 5.0
    safety_buffer_minutes: float = 8.0
    boarding_cutoff_minutes: int = 10
    fresh_data_seconds: int = 300
    stale_data_seconds: int = 900
    min_safe_confidence: float = 0.55

    def __post_init__(self) -> None:
        if self.caution_buffer_minutes <= self.high_risk_buffer_minutes:
            raise ValueError("caution threshold must be greater than high-risk threshold")
        if self.high_risk_buffer_minutes < 0:
            raise ValueError("high-risk threshold cannot be negative")
        if not 0 < self.stale_data_seconds:
            raise ValueError("stale_data_seconds must be positive")
        if self.fresh_data_seconds > self.stale_data_seconds:
            raise ValueError("fresh data window cannot exceed stale threshold")
        if not 0 <= self.min_safe_confidence <= 1:
            raise ValueError("min_safe_confidence must be between 0 and 1")

    def as_dict(self) -> dict[str, float | int]:
        return {
            "caution_buffer_minutes": self.caution_buffer_minutes,
            "high_risk_buffer_minutes": self.high_risk_buffer_minutes,
            "safety_buffer_minutes": self.safety_buffer_minutes,
            "boarding_cutoff_minutes": self.boarding_cutoff_minutes,
            "fresh_data_seconds": self.fresh_data_seconds,
            "stale_data_seconds": self.stale_data_seconds,
            "min_safe_confidence": self.min_safe_confidence,
        }


@dataclass(frozen=True)
class ConnectionRiskContext:
    """All inputs required to evaluate one connection.

    Datetimes must be timezone-aware. The engine never guesses missing values:
    a missing transfer time or estimated arrival produces ``UNKNOWN`` rather
    than being treated as zero.
    """

    first_train_number: str
    connecting_train_number: str
    interchange_station_code: str
    interchange_station_name: str
    first_train_scheduled_arrival: datetime
    first_train_estimated_arrival: datetime | None
    connecting_scheduled_departure: datetime
    boarding_cutoff_minutes: int
    platform_transfer_minutes: float | None
    transfer_source: str
    safety_buffer_minutes: float
    from_platform: str | None = None
    to_platform: str | None = None
    data_captured_at: datetime | None = None
    data_source: str = DataSource.SIMULATED.value
    is_live: bool = False
    provider_confidence: float | None = None
    first_train_cancelled: bool = False
    connecting_train_cancelled: bool = False
    now: datetime | None = None
    # Optional explanation of how walking/boarding/safety values were resolved
    # (for example from a passenger's transfer profile). It never changes the
    # deterministic formula; it is recorded so the result can be explained.
    personalisation: dict | None = None


@dataclass(frozen=True)
class RiskAssessment:
    risk_level: RiskLevel
    risk_score: int
    feasibility: Feasibility
    confidence: Confidence
    confidence_score: float
    connection_buffer_minutes: float | None
    available_transfer_minutes: float | None
    required_transfer_minutes: float | None
    usable_transfer_minutes: float | None
    boarding_cutoff_minutes: float
    transfer_minutes: float | None
    safety_buffer_minutes: float
    uncertainty_minutes: float
    data_freshness_seconds: float | None
    is_data_stale: bool
    reasons: list[str] = field(default_factory=list)
    recommended_action: str = ""
    breakdown: dict = field(default_factory=dict)
    thresholds: dict = field(default_factory=dict)

    def to_analysis_values(self) -> dict:
        """Map to columns on ``ConnectionAnalysis``."""
        return {
            "risk_level": self.risk_level.value,
            "risk_score": self.risk_score,
            "feasibility": self.feasibility.value,
            "confidence": self.confidence.value,
            "connection_buffer_minutes": self.connection_buffer_minutes,
            "available_transfer_minutes": self.available_transfer_minutes,
            "required_transfer_minutes": self.required_transfer_minutes,
            "usable_transfer_minutes": self.usable_transfer_minutes,
            "boarding_cutoff_minutes": self.boarding_cutoff_minutes,
            "transfer_minutes": self.transfer_minutes,
            "safety_buffer_minutes": self.safety_buffer_minutes,
            "uncertainty_minutes": self.uncertainty_minutes,
            "data_freshness_seconds": self.data_freshness_seconds,
            "is_data_stale": self.is_data_stale,
            "reasons": self.reasons,
            "recommended_action": self.recommended_action,
            "breakdown": self.breakdown,
        }
