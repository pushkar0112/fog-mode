"""Alternative connection recommendation engine.

Alternatives are only proposed from timetable data returned by the provider.
When the provider has no suitable services, the engine says so explicitly
instead of inventing trains or availability.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.constants import (
    Feasibility,
    RiskLevel,
    TrainStatus,
    format_ist_date,
    format_ist_time,
)
from app.models import JourneyLeg, Station, User
from app.services.risk_engine.engine import score_feasibility
from app.services.train_data.service import LegRuntime, TrainDataService
from app.services.train_data.types import Timetable


@dataclass
class AlternativeCandidate:
    timetable: Timetable
    service_date: object
    from_platform: str | None
    to_platform: str | None
    scheduled_departure: datetime
    scheduled_arrival: datetime
    estimated_departure: datetime | None
    estimated_arrival: datetime | None
    transfer_buffer_minutes: float
    feasibility: Feasibility
    rank: int
    reason: str
    data_source: str
    is_live: bool
    data_freshness_seconds: float | None


@dataclass
class AlternativeSearchResult:
    candidates: list[AlternativeCandidate]
    message: str


def _plural(count: int) -> str:
    return "alternative" if count == 1 else "alternatives"


def find_alternatives(
    db: Session,
    data_service: TrainDataService,
    from_leg: JourneyLeg,
    to_leg: JourneyLeg,
    from_runtime: LegRuntime,
    user: User,
    *,
    now: datetime | None = None,
    limit: int = 5,
    search_horizon_hours: int = 12,
) -> AlternativeSearchResult:
    now = now or datetime.now(UTC)
    interchange: Station = from_leg.to_station
    final_destination: Station = to_leg.to_station
    estimated_arrival = from_runtime.estimated_arrival

    if estimated_arrival is None or from_runtime.is_stale or from_runtime.is_cancelled:
        return AlternativeSearchResult(
            candidates=[],
            message=(
                "Alternatives cannot be evaluated until the first train's estimated "
                "arrival is known and up to date."
            ),
        )

    timetables = data_service.search_alternatives_timetables(
        interchange.code,
        final_destination.code,
        earliest_departure=estimated_arrival,
        latest_departure=estimated_arrival + timedelta(hours=search_horizon_hours),
        exclude_train_numbers={from_leg.train.number, to_leg.train.number},
        limit=24,
    )

    if not timetables:
        return AlternativeSearchResult(
            candidates=[],
            message=(
                f"No other services from {interchange.code} to {final_destination.code} were "
                f"found in the provider timetable for the next {search_horizon_hours} hours. "
                "No alternative is invented when provider data is unavailable."
            ),
        )

    safety_buffer = float(
        user.safety_buffer_minutes if user is not None else settings.risk_safety_buffer_minutes
    )
    cutoff = float(settings.risk_boarding_cutoff_minutes)
    candidates: list[AlternativeCandidate] = []
    seen: set[tuple[str, str]] = set()

    for timetable in timetables:
        origin_stop = timetable.stop_for(interchange.code)
        destination_stop = timetable.stop_for(final_destination.code)
        if (
            origin_stop is None
            or destination_stop is None
            or origin_stop.sequence >= destination_stop.sequence
            or origin_stop.scheduled_departure is None
            or destination_stop.scheduled_arrival is None
            or destination_stop.scheduled_arrival <= origin_stop.scheduled_departure
        ):
            continue

        key = (timetable.train_number, timetable.service_date.isoformat())
        if key in seen:
            continue
        seen.add(key)

        status = data_service.provider.get_running_status(
            timetable.train_number, timetable.service_date, now=now
        )
        if status is not None and status.status is TrainStatus.CANCELLED:
            continue

        known_status = bool(
            status is not None
            and not status.is_stale(now)
            and status.status in {TrainStatus.ON_TIME, TrainStatus.DELAYED}
            and status.delay_minutes is not None
        )
        platform = origin_stop.platform
        if known_status and status:
            platform = status.stop_platforms.get(interchange.code) or platform
        transfer = data_service.get_transfer_estimate(
            interchange.code,
            from_runtime.to_platform,
            platform,
        )
        if transfer.minutes is None:
            # Cannot judge feasibility without a defensible transfer estimate.
            continue

        departure_delay = (
            status.delay_for_station(interchange.code) if known_status and status else 0
        )
        arrival_delay = (
            status.delay_for_station(final_destination.code) if known_status and status else 0
        )
        estimated_departure = origin_stop.scheduled_departure + timedelta(minutes=departure_delay)
        estimated_arrival_at_destination = destination_stop.scheduled_arrival + timedelta(
            minutes=arrival_delay
        )
        available = (estimated_departure - estimated_arrival).total_seconds() / 60.0
        required = transfer.minutes + safety_buffer + cutoff
        buffer = available - required
        feasibility = score_feasibility(buffer)

        # Only feasible/marginal services are recommended. An infeasible train
        # would be noise and could imply a connection that cannot be made.
        if buffer < 0:
            continue

        freshness = status.freshness_seconds(now) if status else None
        if status is None:
            source_note = (
                " Based on the provider timetable; no running status was supplied."
                if not timetable.is_live
                else " Based on the live provider timetable; no running status was supplied."
            )
        elif status.is_stale(now):
            source_note = " Status data is stale, so this recommendation is timetable-based."
        elif not known_status:
            source_note = " Running status is unknown; this uses the scheduled timetable."
        else:
            source_note = ""
        booked_departure = format_ist_time(to_leg.scheduled_departure)
        reason = (
            f"Better than booked {to_leg.train.number} ({booked_departure}): departs "
            f"{interchange.code} at {format_ist_time(estimated_departure)} "
            f"({format_ist_date(estimated_departure)}), after your estimated "
            f"{format_ist_time(estimated_arrival)} arrival. Transfer + boarding needs "
            f"{required:.0f} min, leaving a {buffer:+.0f} min buffer.{source_note}"
        )
        candidates.append(
            AlternativeCandidate(
                timetable=timetable,
                service_date=timetable.service_date,
                from_platform=from_runtime.to_platform,
                to_platform=platform,
                scheduled_departure=origin_stop.scheduled_departure,
                scheduled_arrival=destination_stop.scheduled_arrival,
                estimated_departure=estimated_departure,
                estimated_arrival=estimated_arrival_at_destination,
                transfer_buffer_minutes=round(buffer, 1),
                feasibility=feasibility,
                rank=0,
                reason=reason,
                data_source=(
                    status.data_source if known_status and status else timetable.data_source
                ),
                is_live=status.is_live if known_status and status else timetable.is_live,
                data_freshness_seconds=round(freshness, 1) if freshness is not None else None,
            )
        )

    if not candidates:
        return AlternativeSearchResult(
            candidates=[],
            message=(
                "The provider timetable has services on this route, but none leave enough "
                "time for a feasible transfer after your estimated arrival. No alternative "
                "is recommended rather than fabricating availability."
            ),
        )

    candidates.sort(
        key=lambda candidate: (
            candidate.estimated_departure or candidate.scheduled_departure,
            -candidate.transfer_buffer_minutes,
        )
    )
    # Keep the earliest feasible departure per train; later days are only useful
    # if no earlier service exists. This avoids ranking a next-day train above a
    # same-day alternative simply because it has a larger buffer.
    unique_candidates: list[AlternativeCandidate] = []
    seen_trains: set[str] = set()
    for candidate in candidates:
        if candidate.timetable.train_number in seen_trains:
            continue
        seen_trains.add(candidate.timetable.train_number)
        unique_candidates.append(candidate)
        if len(unique_candidates) >= limit:
            break

    for index, candidate in enumerate(unique_candidates, start=1):
        candidate.rank = index

    return AlternativeSearchResult(
        candidates=unique_candidates,
        message=(
            f"{len(unique_candidates)} feasible {_plural(len(unique_candidates))} found from "
            f"{interchange.code} to {final_destination.code}, ranked by earliest departure."
        ),
    )


def risk_requires_alternatives(risk_level: str) -> bool:
    return risk_level in {RiskLevel.HIGH_RISK.value, RiskLevel.MISSED.value}
