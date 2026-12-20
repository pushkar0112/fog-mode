"""Alternative connection recommendation engine.

Alternatives are only proposed from timetable data returned by the provider.
When the provider has no suitable services, the engine says so explicitly
instead of inventing trains or availability.

Candidate feasibility uses the same effective passenger requirements as the
risk engine: a profile walking override replaces the provider transfer
estimate, and boarding allowance and safety buffer are each counted once.
Stale or missing running status is never presented as a guaranteed delay; the
candidate is marked as timetable-only instead.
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

DATA_BASIS_FRESH_RUNNING = "fresh_running"
DATA_BASIS_TIMETABLE_ONLY = "timetable_only"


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
    walking_minutes: float | None = None
    boarding_allowance_minutes: float | None = None
    safety_buffer_minutes: float | None = None
    personalised_required_minutes: float | None = None
    waiting_minutes: float | None = None
    data_basis: str = DATA_BASIS_TIMETABLE_ONLY
    additional_transfers: int = 0
    walking_source: str | None = None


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
    walking_override_minutes: float | None = None,
    boarding_allowance_minutes: float | None = None,
    safety_buffer_minutes: float | None = None,
    profile_name: str | None = None,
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

    legacy_safety = float(
        user.safety_buffer_minutes if user is not None else settings.risk_safety_buffer_minutes
    )
    safety = (
        float(safety_buffer_minutes) if safety_buffer_minutes is not None else legacy_safety
    )
    boarding = (
        float(boarding_allowance_minutes)
        if boarding_allowance_minutes is not None
        else float(settings.risk_boarding_cutoff_minutes)
    )
    walking_override = (
        float(walking_override_minutes) if walking_override_minutes is not None else None
    )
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

        # Profile walking override replaces the provider estimate for this
        # alternative. Without an override, an unavailable provider estimate
        # means feasibility cannot be judged.
        if walking_override is not None:
            walking = walking_override
            walking_source = "profile_walking_estimate"
            walking_note = f"walking {walking:.0f} min from profile '{profile_name or 'saved'}'"
        else:
            if transfer.minutes is None:
                continue
            walking = float(transfer.minutes)
            walking_source = transfer.source
            walking_note = f"walking {walking:.0f} min from provider transfer estimate"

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
        waiting = (estimated_departure - estimated_arrival).total_seconds() / 60.0
        required = round(walking + boarding + safety, 1)
        buffer = round(available - required, 1)
        feasibility = score_feasibility(buffer)

        # Only feasible/marginal services are recommended. An infeasible train
        # would be noise and could imply a connection that cannot be made.
        if buffer < 0:
            continue

        freshness = status.freshness_seconds(now) if status else None
        if known_status:
            data_basis = DATA_BASIS_FRESH_RUNNING
            if status is not None and status.delay_minutes:
                source_note = (
                    " Current running status shows this train running "
                    f"{status.delay_minutes} min late; delays can still change."
                )
            else:
                source_note = " Current running status shows this train on time."
        else:
            data_basis = DATA_BASIS_TIMETABLE_ONLY
            if status is not None and status.is_stale(now):
                source_note = (
                    " Timetable only: the running status for this train is stale, so its "
                    "old delay is not treated as guaranteed."
                )
            elif status is not None and status.status not in {
                TrainStatus.ON_TIME,
                TrainStatus.DELAYED,
                TrainStatus.CANCELLED,
            }:
                source_note = (
                    " Timetable only: current running status is unavailable for this train; "
                    "the scheduled timetable is used."
                )
            else:
                source_note = (
                    " Timetable only: no running status was supplied for this train; "
                    "the scheduled timetable is used. Check before boarding."
                )

        booked_departure = format_ist_time(to_leg.scheduled_departure)
        reason = (
            f"Better than booked {to_leg.train.number} ({booked_departure}): departs "
            f"{interchange.code} at {format_ist_time(estimated_departure)} "
            f"({format_ist_date(estimated_departure)}), reaching "
            f"{final_destination.code} at {format_ist_time(estimated_arrival_at_destination)}. "
            f"Your transfer needs {required:.0f} min ({walking_note} + {boarding:.0f} min "
            f"boarding + {safety:.0f} min safety), leaving a {buffer:+.0f} min buffer after "
            f"your estimated {format_ist_time(estimated_arrival)} arrival."
            f"{source_note}"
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
                transfer_buffer_minutes=buffer,
                feasibility=feasibility,
                rank=0,
                reason=reason,
                data_source=(
                    status.data_source if known_status and status else timetable.data_source
                ),
                is_live=status.is_live if known_status and status else timetable.is_live,
                data_freshness_seconds=round(freshness, 1) if freshness is not None else None,
                walking_minutes=round(walking, 1),
                boarding_allowance_minutes=round(boarding, 1),
                safety_buffer_minutes=round(safety, 1),
                personalised_required_minutes=required,
                waiting_minutes=round(max(0.0, waiting), 1),
                data_basis=data_basis,
                additional_transfers=0,
                walking_source=walking_source,
            )
        )

    if not candidates:
        return AlternativeSearchResult(
            candidates=[],
            message=(
                "The provider timetable has services on this route, but none leave enough "
                "time for a transfer using your saved walking, boarding and safety "
                "requirements. No alternative is recommended rather than fabricating "
                "availability."
            ),
        )

    # Rank by: physical transfer feasibility, earliest arrival at the onward
    # destination, shortest waiting time, data reliability (current running
    # status before timetable-only), then largest remaining buffer and
    # earliest departure. All candidates are direct (no extra transfers);
    # personal mobility is already inside each candidate's feasibility.
    candidates.sort(
        key=lambda candidate: (
            0 if candidate.feasibility is Feasibility.FEASIBLE else 1,
            candidate.estimated_arrival or candidate.scheduled_arrival,
            candidate.waiting_minutes if candidate.waiting_minutes is not None else 1e9,
            0 if candidate.data_basis == DATA_BASIS_FRESH_RUNNING else 1,
            -candidate.transfer_buffer_minutes,
            candidate.estimated_departure or candidate.scheduled_departure,
        )
    )
    # Keep the best-ranked candidate per train; later days are only useful if
    # no better service on that train exists.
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
            f"{interchange.code} to {final_destination.code}. Ranked by feasibility, "
            "destination arrival, waiting time and data reliability for your requirements."
        ),
    )


def risk_requires_alternatives(risk_level: str) -> bool:
    return risk_level in {RiskLevel.HIGH_RISK.value, RiskLevel.MISSED.value}
