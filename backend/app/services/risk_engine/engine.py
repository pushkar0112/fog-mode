"""Deterministic, explainable connection-feasibility engine.

The engine is a pure function of its inputs and configured thresholds. It has
no knowledge of FastAPI, SQLAlchemy, or a particular train-data provider.

See docs/RISK_ENGINE.md for the full formula and decision table.
"""

from __future__ import annotations

import math
from datetime import datetime

from app.core.config import Settings, get_settings
from app.core.constants import Confidence, Feasibility, RiskLevel, format_ist_time
from app.services.risk_engine.types import (
    ConnectionRiskContext,
    RiskAssessment,
    RiskThresholds,
)

KNOWN_TRANSFER_SOURCES = {
    "platform_matrix",
    "station_default_known_platforms",
    "station_default_unknown_platform",
    "manual_estimate",
    "profile_walking_estimate",
}


def delay_tolerances(
    buffer_minutes: float | None,
    thresholds: RiskThresholds,
    *,
    level: RiskLevel | None = None,
) -> tuple[float, float]:
    """Extra incoming delay the connection can absorb before it gets worse.

    Arrival delay reduces the margin minute for minute (assuming the onward
    departure does not change). Only connections with a usable margin can
    tolerate extra delay; MISSED and UNKNOWN connections tolerate none.
    """
    if buffer_minutes is None or level in {RiskLevel.MISSED, RiskLevel.UNKNOWN}:
        return 0.0, 0.0
    before_negative = max(0.0, round(buffer_minutes, 1))
    before_high_risk = max(
        0.0, round(buffer_minutes - thresholds.high_risk_buffer_minutes, 1)
    )
    return before_negative, before_high_risk


def thresholds_from_settings(settings: Settings | None = None) -> RiskThresholds:
    settings = settings or get_settings()
    return RiskThresholds(
        caution_buffer_minutes=settings.risk_caution_buffer_minutes,
        high_risk_buffer_minutes=settings.risk_high_risk_buffer_minutes,
        safety_buffer_minutes=settings.risk_safety_buffer_minutes,
        boarding_cutoff_minutes=settings.risk_boarding_cutoff_minutes,
        fresh_data_seconds=settings.risk_fresh_data_seconds,
        stale_data_seconds=settings.risk_stale_data_seconds,
        min_safe_confidence=settings.risk_min_safe_confidence,
    )


def _minutes_between(later: datetime, earlier: datetime) -> float:
    return (later - earlier).total_seconds() / 60.0


def _require_aware(value: datetime, label: str) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{label} must be timezone-aware")


def _freshness_seconds(now: datetime, captured_at: datetime | None) -> float | None:
    if captured_at is None:
        return None
    _require_aware(captured_at, "data_captured_at")
    return max(0.0, (now - captured_at).total_seconds())


def _confidence_score(
    *,
    provider_confidence: float | None,
    freshness_ratio: float,
    transfer_source: str,
    platforms_known: bool,
) -> float:
    # Start from the provider's own confidence; simulated data is honest about
    # being simulated but is internally consistent, so no live-only penalty.
    score = provider_confidence if provider_confidence is not None else 0.85
    score = max(0.0, min(1.0, score))
    # Freshness penalty grows linearly until the staleness limit (max 30%).
    score -= min(0.30, max(0.0, freshness_ratio) * 0.30)
    if transfer_source not in KNOWN_TRANSFER_SOURCES:
        score -= 0.20
    elif transfer_source != "platform_matrix":
        score -= 0.08
    if not platforms_known:
        score -= 0.04
    return round(max(0.05, min(0.98, score)), 2)


def _confidence_band(score: float) -> Confidence:
    if score >= 0.70:
        return Confidence.HIGH
    if score >= 0.45:
        return Confidence.MEDIUM
    return Confidence.LOW


def _risk_score(
    level: RiskLevel, buffer_minutes: float | None, caution: float, high_risk: float = 5.0
) -> int:
    """A 0-100 score that increases as the connection becomes less safe."""
    if level is RiskLevel.MISSED:
        return 100
    if level is RiskLevel.UNKNOWN:
        return 50
    if buffer_minutes is None:
        return 50
    if level is RiskLevel.HIGH_RISK:
        # 70 at the configured high-risk threshold, trending to 90 when buffer falls.
        severity = min(1.0, max(0.0, (high_risk - buffer_minutes) / 15.0))
        return int(round(70 + severity * 20))
    if level is RiskLevel.CAUTION:
        ratio = min(1.0, max(0.0, buffer_minutes / caution))
        return int(round(35 + (1 - ratio) * 20))
    safe_ratio = min(1.0, max(0.0, buffer_minutes / (caution * 2)))
    return int(round(5 + (1 - safe_ratio) * 15))


def _data_source_suffix(context: ConnectionRiskContext) -> str:
    if context.is_live:
        return "."
    if context.data_source == "simulated":
        return " (simulated demo data)."
    if context.data_source == "mixed":
        return " (mixed sources; not all legs are live)."
    return " (not live)."


def evaluate_connection(
    context: ConnectionRiskContext,
    thresholds: RiskThresholds | None = None,
) -> RiskAssessment:
    """Evaluate a single connection.

    Decision order:
    1. Unknown/cancelled critical data -> UNKNOWN/MISSED.
    2. Stale data -> UNKNOWN.
    3. Arrival at/after boarding cutoff -> MISSED.
    4. Buffer below thresholds -> HIGH_RISK / CAUTION / SAFE.
    """
    thresholds = thresholds or RiskThresholds()
    now = context.now or datetime.now(tz=context.first_train_scheduled_arrival.tzinfo)
    _require_aware(context.first_train_scheduled_arrival, "first_train_scheduled_arrival")
    _require_aware(context.connecting_scheduled_departure, "connecting_scheduled_departure")
    _require_aware(now, "now")
    if context.first_train_estimated_arrival is not None:
        _require_aware(context.first_train_estimated_arrival, "first_train_estimated_arrival")

    freshness = _freshness_seconds(now, context.data_captured_at)
    freshness_ratio = 0.0
    if freshness is not None:
        freshness_ratio = min(1.0, freshness / thresholds.stale_data_seconds)

    platforms_known = bool(context.from_platform and context.to_platform)
    confidence_score = _confidence_score(
        provider_confidence=context.provider_confidence,
        freshness_ratio=freshness_ratio,
        transfer_source=context.transfer_source,
        platforms_known=platforms_known,
    )
    confidence = _confidence_band(confidence_score)
    uncertainty = round(max(0.0, (1.0 - confidence_score) * 20.0), 1)

    base_breakdown: dict = {
        "formula": {
            "available_transfer": "connecting_departure - first_train_estimated_arrival",
            "required_transfer": "platform_transfer + safety_buffer",
            "usable_transfer": "available_transfer - boarding_cutoff",
            "connection_buffer": "usable_transfer - required_transfer",
            "available_time": "connecting_departure - incoming_estimated_arrival",
            "personalised_required_time": (
                "walking_requirement + boarding_allowance + safety_buffer"
            ),
            "remaining_margin": "available_time - personalised_required_time",
            "additional_delay_tolerance": (
                "max(0, remaining_margin) - extra incoming delay before margin reaches zero"
            ),
        },
        "thresholds": thresholds.as_dict(),
        "data": {
            "source": context.data_source,
            "is_live": context.is_live,
            "captured_at": context.data_captured_at.isoformat()
            if context.data_captured_at
            else None,
            "freshness_seconds": round(freshness, 1) if freshness is not None else None,
            "fresh_data_seconds": thresholds.fresh_data_seconds,
            "stale_data_seconds": thresholds.stale_data_seconds,
            "provider_confidence": context.provider_confidence,
        },
        "times": {
            "scheduled_arrival": context.first_train_scheduled_arrival.isoformat(),
            "estimated_arrival": context.first_train_estimated_arrival.isoformat()
            if context.first_train_estimated_arrival
            else None,
            "connecting_departure": context.connecting_scheduled_departure.isoformat(),
            "transfer_source": context.transfer_source,
            "from_platform": context.from_platform,
            "to_platform": context.to_platform,
        },
    }
    if context.personalisation is not None:
        base_breakdown["personalisation"] = context.personalisation

    def result(
        level: RiskLevel,
        *,
        feasibility: Feasibility,
        reasons: list[str],
        action: str,
        buffer_minutes: float | None = None,
        available: float | None = None,
        required: float | None = None,
        usable: float | None = None,
        breakdown_extra: dict | None = None,
        conf: Confidence | None = None,
        conf_score: float | None = None,
    ) -> RiskAssessment:
        breakdown = {**base_breakdown}
        if breakdown_extra:
            breakdown.update(breakdown_extra)
        if "calculation" in breakdown and "remaining_margin_minutes" in breakdown["calculation"]:
            breakdown["calculation"]["remaining_margin_minutes"] = round(buffer_minutes, 1)
        tolerance, before_high_risk = delay_tolerances(buffer_minutes, thresholds, level=level)
        if "calculation" in breakdown:
            breakdown["calculation"]["additional_delay_tolerance_minutes"] = tolerance
            breakdown["calculation"]["delay_tolerance_before_high_risk_minutes"] = before_high_risk
        breakdown["delay_tolerance"] = {
            "additional_delay_tolerance_minutes": tolerance,
            "delay_tolerance_before_high_risk_minutes": before_high_risk,
            "assumption": (
                "The onward train departs as currently estimated; each extra minute of "
                "incoming delay reduces the remaining margin by one minute."
            ),
        }
        breakdown["result"] = {
            "risk_level": level.value,
            "feasibility": feasibility.value,
            "confidence": (conf or confidence).value,
        }
        return RiskAssessment(
            risk_level=level,
            risk_score=_risk_score(
                level,
                buffer_minutes,
                thresholds.caution_buffer_minutes,
                thresholds.high_risk_buffer_minutes,
            ),
            feasibility=feasibility,
            confidence=conf or confidence,
            confidence_score=round(conf_score if conf_score is not None else confidence_score, 2),
            connection_buffer_minutes=round(buffer_minutes, 1)
            if buffer_minutes is not None
            else None,
            available_transfer_minutes=round(available, 1) if available is not None else None,
            required_transfer_minutes=round(required, 1) if required is not None else None,
            usable_transfer_minutes=round(usable, 1) if usable is not None else None,
            boarding_cutoff_minutes=float(context.boarding_cutoff_minutes),
            transfer_minutes=round(context.platform_transfer_minutes, 1)
            if context.platform_transfer_minutes is not None
            else None,
            safety_buffer_minutes=float(context.safety_buffer_minutes),
            uncertainty_minutes=uncertainty,
            data_freshness_seconds=round(freshness, 1) if freshness is not None else None,
            is_data_stale=bool(freshness is not None and freshness > thresholds.stale_data_seconds),
            reasons=reasons,
            recommended_action=action,
            breakdown=breakdown,
            thresholds=thresholds.as_dict(),
        )

    connection_label = (
        f"{context.first_train_number} → {context.connecting_train_number} at "
        f"{context.interchange_station_name} ({context.interchange_station_code})"
    )

    # --- Guard rails: never assert a connection is safe without evidence. ----
    if context.first_train_cancelled:
        return result(
            RiskLevel.MISSED,
            feasibility=Feasibility.INFEASIBLE,
            reasons=[
                f"{context.first_train_number} is reported cancelled.",
                f"The {connection_label} connection cannot be made on this service.",
                f"Data source: {context.data_source}.",
            ],
            action="Book an alternative first train. This connection is not available.",
            breakdown_extra={"blocking_reason": "first_train_cancelled"},
        )

    if context.connecting_train_cancelled:
        return result(
            RiskLevel.MISSED,
            feasibility=Feasibility.INFEASIBLE,
            reasons=[
                f"{context.connecting_train_number} is reported cancelled.",
                "The booked onward train will not run.",
                f"Data source: {context.data_source}.",
            ],
            action="Choose another onward connection from the alternatives list.",
            breakdown_extra={"blocking_reason": "connecting_train_cancelled"},
        )

    if context.first_train_estimated_arrival is None:
        return result(
            RiskLevel.UNKNOWN,
            feasibility=Feasibility.UNKNOWN,
            reasons=[
                "The estimated arrival of the first train is unavailable.",
                "Fog Mode does not assume an on-time arrival without evidence.",
            ],
            action="Check official station displays and allow extra transfer time.",
            breakdown_extra={"blocking_reason": "missing_estimated_arrival"},
            conf=Confidence.LOW,
            conf_score=min(confidence_score, 0.3),
        )

    estimated_arrival = context.first_train_estimated_arrival
    connecting_departure = context.connecting_scheduled_departure

    if context.platform_transfer_minutes is None:
        return result(
            RiskLevel.UNKNOWN,
            feasibility=Feasibility.UNKNOWN,
            reasons=[
                f"Platform transfer time at {context.interchange_station_name} is unknown.",
                "A missing transfer time is never treated as zero.",
            ],
            action="Verify the transfer time with station staff before relying on this connection.",
            breakdown_extra={"blocking_reason": "missing_platform_transfer"},
            conf=Confidence.LOW,
            conf_score=min(confidence_score, 0.35),
        )

    if context.data_captured_at is None:
        return result(
            RiskLevel.UNKNOWN,
            feasibility=Feasibility.UNKNOWN,
            reasons=[
                "A train update or its timestamp is missing for at least one leg.",
                "Freshness cannot be verified, so the connection cannot be confirmed as safe.",
            ],
            action="Check official updates before relying on this connection.",
            breakdown_extra={"blocking_reason": "missing_data_timestamp"},
            conf=Confidence.LOW,
            conf_score=min(confidence_score, 0.3),
        )

    available = _minutes_between(connecting_departure, estimated_arrival)
    usable = available - context.boarding_cutoff_minutes
    required = context.platform_transfer_minutes + context.safety_buffer_minutes
    buffer = usable - required
    cutoff_deadline = connecting_departure.timestamp() - context.boarding_cutoff_minutes * 60
    arrival_ts = estimated_arrival.timestamp()

    calculation = {
        "available_transfer_minutes": round(available, 1),
        "usable_transfer_minutes": round(usable, 1),
        "required_transfer_minutes": round(required, 1),
        "connection_buffer_minutes": round(buffer, 1),
        "remaining_margin_minutes": round(buffer, 1),
        "walking_requirement_minutes": round(context.platform_transfer_minutes, 1),
        "boarding_allowance_minutes": round(float(context.boarding_cutoff_minutes), 1),
        "safety_buffer_minutes": round(float(context.safety_buffer_minutes), 1),
        "personalised_required_minutes": round(
            context.platform_transfer_minutes
            + float(context.boarding_cutoff_minutes)
            + context.safety_buffer_minutes,
            1,
        ),
        "boarding_cutoff_deadline": datetime.fromtimestamp(
            cutoff_deadline, tz=connecting_departure.tzinfo
        ).isoformat(),
        "transfer_minutes": context.platform_transfer_minutes,
        "uncertainty_minutes": uncertainty,
        "safety_buffer_requirement_minutes": context.safety_buffer_minutes,
    }

    # --- Staleness: a reliable conclusion is impossible. ---------------------
    if freshness is not None and freshness > thresholds.stale_data_seconds:
        return result(
            RiskLevel.UNKNOWN,
            feasibility=Feasibility.UNKNOWN,
            reasons=[
                f"Train status is {int(freshness // 60)} minutes old, beyond the "
                f"{thresholds.stale_data_seconds // 60}-minute reliability limit.",
                f"The last estimate implies a {buffer:+.0f} minute buffer, but it is too stale "
                "to confirm the connection.",
                f"Data source: {context.data_source} (not live)."
                if not context.is_live
                else f"Data source: {context.data_source}.",
            ],
            action="Check official updates. Do not rely on this estimate until it refreshes.",
            buffer_minutes=buffer,
            available=available,
            required=required,
            usable=usable,
            breakdown_extra={"calculation": calculation, "blocking_reason": "stale_data"},
            conf=Confidence.LOW,
            conf_score=min(confidence_score, 0.3),
        )

    # --- Missed: arrival is at/after the boarding cutoff. --------------------
    if arrival_ts >= cutoff_deadline:
        late_by = (arrival_ts - cutoff_deadline) / 60.0
        return result(
            RiskLevel.MISSED,
            feasibility=Feasibility.INFEASIBLE,
            reasons=[
                f"Estimated arrival is {format_ist_time(estimated_arrival)} at "
                f"{context.interchange_station_name}.",
                f"{context.connecting_train_number} departs at "
                f"{format_ist_time(connecting_departure)} with a "
                f"{context.boarding_cutoff_minutes}-minute boarding cutoff.",
                f"The boarding cutoff was passed by {late_by:.0f} minute(s).",
                f"Data source: {context.data_source}{_data_source_suffix(context)}",
            ],
            action=(
                f"The connection is no longer catchable. Choose an alternative onward train "
                f"from {context.interchange_station_name}."
            ),
            buffer_minutes=buffer,
            available=available,
            required=required,
            usable=usable,
            breakdown_extra={"calculation": calculation, "minutes_past_cutoff": round(late_by, 1)},
        )

    # --- Risk classification by remaining buffer. ---------------------------
    personalised_required = required + context.boarding_cutoff_minutes
    common_reasons = [
        f"Estimated arrival {format_ist_time(estimated_arrival)} → "
        f"{context.connecting_train_number} departs "
        f"{format_ist_time(connecting_departure)} "
        f"({available:.0f} min available, {context.boarding_cutoff_minutes} min boarding cutoff).",
        f"Transfer needs {context.platform_transfer_minutes:.0f} min walking + "
        f"{context.boarding_cutoff_minutes} min boarding allowance + "
        f"{context.safety_buffer_minutes:.0f} min safety buffer = "
        f"{personalised_required:.0f} min personalised required time.",
        f"Remaining margin: {buffer:+.0f} min "
        f"(caution below {thresholds.caution_buffer_minutes:.0f} min, "
        f"high risk below {thresholds.high_risk_buffer_minutes:.0f} min).",
    ]

    if buffer < thresholds.high_risk_buffer_minutes:
        return result(
            RiskLevel.HIGH_RISK,
            feasibility=Feasibility.INFEASIBLE,
            reasons=[
                *common_reasons,
                "The remaining buffer is below the high-risk threshold; the transfer is unlikely.",
            ],
            action=(
                f"Review alternative trains from {context.interchange_station_name} now. "
                "Do not wait for the platform announcement."
            ),
            buffer_minutes=buffer,
            available=available,
            required=required,
            usable=usable,
            breakdown_extra={"calculation": calculation},
        )

    uncertainty_penalty_applies = buffer < (thresholds.caution_buffer_minutes + uncertainty)
    needs_caution = (
        buffer < thresholds.caution_buffer_minutes
        or freshness is None
        or freshness > thresholds.fresh_data_seconds
        or not platforms_known
        or confidence_score < thresholds.min_safe_confidence
        or uncertainty_penalty_applies
    )

    if needs_caution:
        caution_reasons = [*common_reasons]
        if buffer < thresholds.caution_buffer_minutes:
            caution_reasons.append(
                f"Buffer is below the {thresholds.caution_buffer_minutes:.0f}-minute "
                "caution threshold."
            )
        if freshness is not None and freshness > thresholds.fresh_data_seconds:
            caution_reasons.append(
                f"Status data is {int(freshness // 60)} min old; recheck before relying on it."
            )
        if not platforms_known:
            caution_reasons.append(
                "Platform information is incomplete; transfer time uses a station-level estimate."
            )
        if confidence_score < thresholds.min_safe_confidence:
            caution_reasons.append(
                "Overall confidence is too low to classify this connection as safe."
            )
        if uncertainty_penalty_applies and buffer >= thresholds.caution_buffer_minutes:
            caution_reasons.append(
                f"Prediction uncertainty (±{uncertainty:.0f} min) could consume the margin."
            )
        return result(
            RiskLevel.CAUTION,
            feasibility=Feasibility.MARGINAL,
            reasons=caution_reasons,
            action=(
                f"Move promptly to the {context.to_platform or 'onward'} platform and keep a "
                "backup option ready. Recheck status before arrival."
            ),
            buffer_minutes=buffer,
            available=available,
            required=required,
            usable=usable,
            breakdown_extra={"calculation": calculation},
        )

    return result(
        RiskLevel.SAFE,
        feasibility=Feasibility.FEASIBLE,
        reasons=[
            *common_reasons,
            "Data is fresh and the remaining buffer exceeds the caution threshold.",
            f"Data source: {context.data_source}{_data_source_suffix(context)}",
        ],
        action=(
            f"Connection is feasible. Head to platform "
            f"{context.to_platform or 'the onward platform'} after arrival. "
            "Recheck status 20 minutes before arrival."
        ),
        buffer_minutes=buffer,
        available=available,
        required=required,
        usable=usable,
        breakdown_extra={"calculation": calculation},
    )


def risk_level_rank(level: str | RiskLevel) -> int:
    """Sort helper: higher means more severe."""
    from app.core.constants import RISK_SEVERITY

    value = level.value if isinstance(level, RiskLevel) else level
    return RISK_SEVERITY.get(value, 0)


def score_feasibility(buffer: float | None) -> Feasibility:
    """Feasibility label for alternative services."""
    if buffer is None:
        return Feasibility.UNKNOWN
    if buffer < 0:
        return Feasibility.INFEASIBLE
    if buffer < 15:
        return Feasibility.MARGINAL
    return Feasibility.FEASIBLE


def is_finite_number(value: float | None) -> bool:
    return value is not None and not math.isnan(value)
