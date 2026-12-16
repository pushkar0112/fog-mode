"""Unit tests for the deterministic connection risk engine."""

from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from app.core.constants import Confidence, Feasibility, RiskLevel
from app.services.risk_engine.engine import evaluate_connection
from app.services.risk_engine.types import ConnectionRiskContext, RiskThresholds

IST = ZoneInfo("Asia/Kolkata")
ARRIVAL = datetime(2026, 12, 20, 11, 30, tzinfo=IST)
DEPARTURE = datetime(2026, 12, 20, 13, 0, tzinfo=IST)
NOW = datetime(2026, 12, 20, 11, 0, tzinfo=IST)


def context(**overrides) -> ConnectionRiskContext:
    values = dict(
        first_train_number="FM1001",
        connecting_train_number="FM2001",
        interchange_station_code="MAS",
        interchange_station_name="MGR Chennai Central",
        first_train_scheduled_arrival=ARRIVAL,
        first_train_estimated_arrival=ARRIVAL,
        connecting_scheduled_departure=DEPARTURE,
        boarding_cutoff_minutes=10,
        platform_transfer_minutes=12,
        transfer_source="platform_matrix",
        safety_buffer_minutes=8,
        from_platform="8",
        to_platform="3",
        data_captured_at=NOW - timedelta(seconds=30),
        data_source="simulated",
        is_live=False,
        provider_confidence=0.9,
        now=NOW,
    )
    values.update(overrides)
    return ConnectionRiskContext(**values)


def thresholds(**overrides) -> RiskThresholds:
    values = dict(
        caution_buffer_minutes=20,
        high_risk_buffer_minutes=5,
        safety_buffer_minutes=8,
        boarding_cutoff_minutes=10,
        fresh_data_seconds=300,
        stale_data_seconds=900,
        min_safe_confidence=0.55,
    )
    values.update(overrides)
    return RiskThresholds(**values)


class TestSafe:
    def test_on_time_connection_is_safe_with_breakdown(self):
        result = evaluate_connection(context(), thresholds())
        assert result.risk_level is RiskLevel.SAFE
        assert result.feasibility is Feasibility.FEASIBLE
        # 90 available - 10 cutoff = 80 usable - (12 transfer + 8 safety) = 60.
        assert result.connection_buffer_minutes == 60.0
        assert result.available_transfer_minutes == 90.0
        assert result.usable_transfer_minutes == 80.0
        assert result.required_transfer_minutes == 20.0
        assert result.reasons
        assert result.breakdown["calculation"]["connection_buffer_minutes"] == 60.0
        assert result.thresholds["caution_buffer_minutes"] == 20
        assert result.confidence in {Confidence.HIGH, Confidence.MEDIUM}

    def test_midnight_crossing_is_handled(self):
        result = evaluate_connection(
            context(
                first_train_scheduled_arrival=datetime(2026, 12, 20, 23, 30, tzinfo=IST),
                first_train_estimated_arrival=datetime(2026, 12, 20, 23, 30, tzinfo=IST),
                connecting_scheduled_departure=datetime(2026, 12, 21, 0, 45, tzinfo=IST),
                boarding_cutoff_minutes=10,
                platform_transfer_minutes=10,
                safety_buffer_minutes=5,
                now=datetime(2026, 12, 20, 23, 0, tzinfo=IST),
                data_captured_at=datetime(2026, 12, 20, 22, 59, tzinfo=IST),
            ),
            thresholds(),
        )
        assert result.risk_level is RiskLevel.SAFE
        assert result.connection_buffer_minutes == 50.0

    def test_zero_minutes_explicitly_provided_is_used_as_zero(self):
        result = evaluate_connection(
            context(platform_transfer_minutes=0.0, from_platform="3", to_platform="3"),
            thresholds(),
        )
        assert result.transfer_minutes == 0.0
        assert result.risk_level is not RiskLevel.UNKNOWN
        assert result.connection_buffer_minutes == 72.0


class TestCautionAndHighRisk:
    def test_moderate_delay_is_caution(self):
        result = evaluate_connection(
            context(first_train_estimated_arrival=ARRIVAL + timedelta(minutes=45)),
            thresholds(),
        )
        assert result.risk_level is RiskLevel.CAUTION
        assert result.feasibility is Feasibility.MARGINAL
        assert result.connection_buffer_minutes == 15.0

    def test_large_delay_is_high_risk(self):
        result = evaluate_connection(
            context(first_train_estimated_arrival=ARRIVAL + timedelta(minutes=75)),
            thresholds(),
        )
        assert result.risk_level is RiskLevel.HIGH_RISK
        assert result.feasibility is Feasibility.INFEASIBLE
        assert result.connection_buffer_minutes == -15.0

    def test_near_cutoff_arrival_is_missed(self):
        result = evaluate_connection(
            context(first_train_estimated_arrival=ARRIVAL + timedelta(minutes=80)),
            thresholds(),
        )
        assert result.risk_level is RiskLevel.MISSED
        assert result.risk_score == 100
        assert result.feasibility is Feasibility.INFEASIBLE
        assert "boarding cutoff" in " ".join(result.reasons).lower()

    def test_arrival_exactly_at_cutoff_deadline_is_missed(self):
        # Departure 13:00, cutoff 10 -> deadline 12:50. Equality must be MISSED.
        result = evaluate_connection(
            context(first_train_estimated_arrival=datetime(2026, 12, 20, 12, 50, tzinfo=IST)),
            thresholds(),
        )
        assert result.risk_level is RiskLevel.MISSED

    def test_connecting_train_departs_before_arrival_is_missed(self):
        result = evaluate_connection(
            context(
                first_train_estimated_arrival=ARRIVAL + timedelta(minutes=120),
                connecting_scheduled_departure=DEPARTURE,
            ),
            thresholds(),
        )
        assert result.risk_level is RiskLevel.MISSED

    def test_platform_information_unknown_causes_caution_not_safe(self):
        result = evaluate_connection(
            context(
                from_platform=None,
                to_platform=None,
                transfer_source="station_default_unknown_platform",
            ),
            thresholds(),
        )
        assert result.risk_level is RiskLevel.CAUTION
        assert any("platform" in reason.lower() for reason in result.reasons)

    def test_data_older_than_fresh_window_causes_caution(self):
        result = evaluate_connection(
            context(data_captured_at=NOW - timedelta(seconds=500)),
            thresholds(),
        )
        assert result.risk_level is RiskLevel.CAUTION
        assert any("old" in reason.lower() for reason in result.reasons)


class TestUnknown:
    def test_missing_estimated_arrival_returns_unknown(self):
        result = evaluate_connection(context(first_train_estimated_arrival=None), thresholds())
        assert result.risk_level is RiskLevel.UNKNOWN
        assert result.confidence is Confidence.LOW
        assert any("estimated arrival" in reason.lower() for reason in result.reasons)

    def test_missing_platform_transfer_is_unknown_never_zero(self):
        result = evaluate_connection(
            context(platform_transfer_minutes=None, transfer_source="unknown_station"),
            thresholds(),
        )
        assert result.risk_level is RiskLevel.UNKNOWN
        assert result.transfer_minutes is None
        assert any("never treated as zero" in reason for reason in result.reasons)

    def test_missing_timestamp_is_unknown(self):
        result = evaluate_connection(context(data_captured_at=None), thresholds())
        assert result.risk_level is RiskLevel.UNKNOWN
        assert any("timestamp" in reason.lower() for reason in result.reasons)

    def test_stale_data_is_unknown(self):
        result = evaluate_connection(
            context(data_captured_at=NOW - timedelta(seconds=1000)), thresholds()
        )
        assert result.risk_level is RiskLevel.UNKNOWN
        assert result.is_data_stale is True
        assert result.data_freshness_seconds == 1000

    def test_naive_datetime_is_rejected(self):
        with pytest.raises(ValueError, match="timezone-aware"):
            evaluate_connection(
                context(first_train_estimated_arrival=datetime(2026, 12, 20, 12, 0)),
                thresholds(),
            )


class TestCancellationAndThresholds:
    def test_cancelled_first_train_is_missed(self):
        result = evaluate_connection(context(first_train_cancelled=True), thresholds())
        assert result.risk_level is RiskLevel.MISSED
        assert any("cancelled" in reason.lower() for reason in result.reasons)

    def test_cancelled_connecting_train_is_missed(self):
        result = evaluate_connection(context(connecting_train_cancelled=True), thresholds())
        assert result.risk_level is RiskLevel.MISSED

    def test_risk_scores_increase_with_severity(self):
        safe = evaluate_connection(context(), thresholds())
        caution = evaluate_connection(
            context(first_train_estimated_arrival=ARRIVAL + timedelta(minutes=45)),
            thresholds(),
        )
        high = evaluate_connection(
            context(first_train_estimated_arrival=ARRIVAL + timedelta(minutes=75)),
            thresholds(),
        )
        missed = evaluate_connection(
            context(first_train_estimated_arrival=ARRIVAL + timedelta(minutes=95)),
            thresholds(),
        )
        assert safe.risk_score < caution.risk_score < high.risk_score < missed.risk_score

    def test_high_risk_score_scales_from_configured_threshold(self):
        custom = thresholds(
            caution_buffer_minutes=40,
            high_risk_buffer_minutes=10,
        )
        # Arrival delayed 72 min -> buffer = -12? Use a buffer just below the new threshold:
        # 90 available - 10 cutoff - (12 + 8) required = 60 baseline.
        # Delaying arrival by 52 min gives buffer = 8, which is below 10 but above 5.
        result = evaluate_connection(
            context(first_train_estimated_arrival=ARRIVAL + timedelta(minutes=52)),
            custom,
        )
        assert result.risk_level is RiskLevel.HIGH_RISK
        assert result.connection_buffer_minutes == 8.0
        # With the configured threshold (10), 8 is two minutes past the anchor, so score > 70.
        assert result.risk_score > 70

    def test_invalid_thresholds_are_rejected(self):
        with pytest.raises(ValueError):
            RiskThresholds(caution_buffer_minutes=5, high_risk_buffer_minutes=10)
        with pytest.raises(ValueError):
            RiskThresholds(fresh_data_seconds=1000, stale_data_seconds=900)
