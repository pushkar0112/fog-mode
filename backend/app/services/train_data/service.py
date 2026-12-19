"""Provider factory and journey-level train data orchestration."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.config import settings
from app.core.constants import DataSource, TrainStatus
from app.core.errors import AppError
from app.models import (
    Journey,
    JourneyLeg,
    Station,
    Train,
    TrainStatusSnapshot,
    User,
)
from app.services.personalisation import resolve_journey_profile, resolve_requirements
from app.services.risk_engine.types import ConnectionRiskContext
from app.services.train_data.base import TrainDataProvider
from app.services.train_data.mock import MockTrainDataProvider
from app.services.train_data.types import (
    ProviderHealth,
    RunningStatus,
    StationInfo,
    Timetable,
    TransferEstimate,
)

logger = logging.getLogger(__name__)


def build_provider(db: Session, name: str | None = None) -> TrainDataProvider:
    """Construct the configured train-data provider."""
    configured = (name or settings.train_data_provider).strip().lower()
    if configured in {"mock", "simulation", "simulated"}:
        return MockTrainDataProvider(db)
    if configured == "railradar":
        from app.services.train_data.railradar import RailRadarProvider

        return RailRadarProvider(db)
    logger.warning(
        "unknown_train_data_provider",
        extra={"provider": configured},
    )
    return MockTrainDataProvider(db)


def ensure_timetable_train(db: Session, timetable: Timetable) -> Train:
    """Return a local Train row for a provider timetable, creating it if needed.

    The seeded catalogue contains only demonstration trains. Live providers can
    return other train numbers and stations; journeys and persisted alternatives
    still reference local foreign keys, so record the provider's actual train and
    endpoint stations without inventing any values.
    """
    number = timetable.train_number.strip().upper()
    existing = db.scalar(select(Train).where(Train.number == number))
    if existing is not None:
        return existing

    def ensure_station(info: StationInfo) -> Station:
        station = db.scalar(select(Station).where(Station.code == info.code.upper()))
        if station is not None:
            return station
        by_id = db.get(Station, info.id)
        if by_id is not None:
            return by_id
        station = Station(
            id=info.id,
            code=info.code.upper(),
            name=info.name or info.code.upper(),
            city=info.city or info.name or info.code.upper(),
            state=info.state or "",
            timezone=info.timezone or settings.demo_station_timezone,
            latitude=info.latitude,
            longitude=info.longitude,
            platform_count=info.platform_count,
            is_demo=False,
        )
        db.add(station)
        db.flush()
        return station

    source_station = ensure_station(timetable.stops[0].station)
    destination_station = ensure_station(timetable.stops[-1].station)
    train = Train(
        id=timetable.train_id,
        number=number,
        name=timetable.train_name,
        operator=timetable.operator or "RailRadar",
        source_station_id=source_station.id,
        destination_station_id=destination_station.id,
        runs_on=list(range(7)),
        data_source=timetable.data_source,
        is_demo=False,
    )
    db.add(train)
    db.flush()
    return train


@dataclass
class LegRuntime:
    """Computed runtime information for one journey leg."""

    leg: JourneyLeg
    train: Train
    timetable: Timetable | None
    status: RunningStatus | None
    from_platform: str | None
    to_platform: str | None
    scheduled_departure: datetime
    scheduled_arrival: datetime
    estimated_departure: datetime | None
    estimated_arrival: datetime | None
    delay_minutes: int | None
    is_cancelled: bool
    data_captured_at: datetime | None
    confidence: float | None
    freshness_seconds: float | None
    is_stale: bool
    data_source: str
    is_live: bool
    note: str | None = None

    @property
    def status_label(self) -> str:
        if self.is_cancelled:
            return TrainStatus.CANCELLED.value
        if self.status is None:
            return TrainStatus.UNKNOWN.value
        return self.status.status.value


class TrainDataService:
    """Coordinates the provider with database journey records."""

    def __init__(self, db: Session, provider: TrainDataProvider | None = None) -> None:
        self.db = db
        self.provider = provider or build_provider(db)

    # ---------------------------------------------------------------- passthrough
    def provider_health(self) -> ProviderHealth:
        return self.provider.health()

    def get_station(self, code: str) -> StationInfo | None:
        return self.provider.get_station(code)

    def search_stations(self, query: str, limit: int = 20) -> list[StationInfo]:
        return self.provider.search_stations(query, limit)

    def get_timetable(self, train_number: str, service_date: date) -> Timetable | None:
        return self.provider.get_timetable(train_number.upper(), service_date)

    def get_transfer_estimate(
        self, station_code: str, from_platform: str | None, to_platform: str | None
    ) -> TransferEstimate:
        return self.provider.get_transfer_estimate(station_code, from_platform, to_platform)

    # ------------------------------------------------------------------- trains
    def get_train(self, train_id: str) -> Train | None:
        import uuid

        try:
            identifier = uuid.UUID(train_id)
        except ValueError:
            train = self.db.scalar(select(Train).where(Train.number == train_id.upper()))
            return train
        return self.db.get(Train, identifier)

    def ensure_baseline_snapshot(
        self, train: Train, service_date: date, *, now: datetime | None = None
    ) -> TrainStatusSnapshot:
        """Create an explicit simulated baseline status if no snapshot exists.

        Journeys no longer call this on creation: a real provider would return a
        fresh observation at read time, and persisting a baseline at registration
        made every later journey look stale. This helper remains for demo tooling
        that wants to materialise a baseline row explicitly.
        """
        now = now or datetime.now(UTC)
        existing = self.db.scalar(
            select(TrainStatusSnapshot)
            .where(
                TrainStatusSnapshot.train_id == train.id,
                TrainStatusSnapshot.service_date == service_date,
            )
            .order_by(TrainStatusSnapshot.captured_at.desc())
            .limit(1)
        )
        if existing:
            return existing
        snapshot = TrainStatusSnapshot(
            train_id=train.id,
            service_date=service_date,
            captured_at=now,
            delay_minutes=0,
            status=TrainStatus.ON_TIME.value,
            confidence=0.9,
            data_source=DataSource.SIMULATED.value,
            is_live=False,
            stale_after_seconds=settings.risk_stale_data_seconds,
            note="Simulated baseline created when the journey was registered.",
        )
        self.db.add(snapshot)
        self.db.flush()
        return snapshot

    def status_for_leg(self, leg: JourneyLeg, *, now: datetime | None = None) -> LegRuntime:
        now = now or datetime.now(UTC)
        train = leg.train
        timetable = self.provider.get_timetable(train.number, leg.service_date)
        if timetable is None:
            timetable = None
        from_stop = timetable.stop_for(leg.from_station.code) if timetable else None
        to_stop = timetable.stop_for(leg.to_station.code) if timetable else None

        status = self.provider.get_running_status(train.number, leg.service_date, now=now)
        from_platform = (
            (status.stop_platforms.get(leg.from_station.code) if status else None)
            or (from_stop.platform if from_stop else None)
        )
        to_platform = (
            (status.stop_platforms.get(leg.to_station.code) if status else None)
            or (to_stop.platform if to_stop else None)
        )

        if status is None or status.status is TrainStatus.UNKNOWN or (
            status.delay_minutes is None and status.status is not TrainStatus.CANCELLED
        ):
            estimated_departure = None
            estimated_arrival = None
            delay = None
            cancelled = False
        elif status.status is TrainStatus.CANCELLED:
            estimated_departure = None
            estimated_arrival = None
            delay = status.delay_minutes
            cancelled = True
        else:
            delay = status.delay_minutes
            cancelled = False
            departure_delay = status.delay_for_station(leg.from_station.code)
            arrival_delay = status.delay_for_station(leg.to_station.code)
            estimated_departure = leg.scheduled_departure + timedelta(minutes=departure_delay)
            estimated_arrival = (
                status.stop_actual_arrivals.get(leg.to_station.code)
                or status.stop_expected_arrivals.get(leg.to_station.code)
                or (leg.scheduled_arrival + timedelta(minutes=arrival_delay))
            )

        freshness = status.freshness_seconds(now) if status else None
        stale = status.is_stale(now) if status else True
        if status is not None:
            data_source = status.data_source
        elif self.provider.data_source == DataSource.SIMULATED.value:
            data_source = DataSource.SIMULATED.value
        else:
            data_source = "unavailable"

        return LegRuntime(
            leg=leg,
            train=train,
            timetable=timetable,
            status=status,
            from_platform=from_platform,
            to_platform=to_platform,
            scheduled_departure=leg.scheduled_departure,
            scheduled_arrival=leg.scheduled_arrival,
            estimated_departure=estimated_departure,
            estimated_arrival=estimated_arrival,
            delay_minutes=delay,
            is_cancelled=cancelled,
            data_captured_at=status.captured_at if status else None,
            confidence=status.confidence if status else None,
            freshness_seconds=freshness,
            is_stale=stale,
            data_source=data_source,
            is_live=status.is_live if status else False,
            note=status.note if status else "Train data unavailable.",
        )

    # -------------------------------------------------------------- connections
    def build_connection_context(
        self,
        journey: Journey,
        from_leg: JourneyLeg,
        to_leg: JourneyLeg,
        from_runtime: LegRuntime,
        to_runtime: LegRuntime,
        user: User,
        *,
        now: datetime | None = None,
    ) -> tuple[ConnectionRiskContext, TransferEstimate]:
        now = now or datetime.now(UTC)
        transfer = self.provider.get_transfer_estimate(
            from_leg.to_station.code,
            from_runtime.to_platform,
            to_runtime.from_platform,
        )
        profile, profile_origin = resolve_journey_profile(self.db, journey, user)
        requirements = resolve_requirements(
            profile=profile,
            provider_walking_minutes=transfer.minutes,
            provider_transfer_source=transfer.source,
            user_safety_buffer_minutes=(
                user.safety_buffer_minutes if user is not None else None
            ),
            default_boarding_allowance_minutes=settings.risk_boarding_cutoff_minutes,
            default_safety_buffer_minutes=settings.risk_safety_buffer_minutes,
        )
        personalisation = requirements.to_dict()
        personalisation["profile_origin"] = profile_origin

        # An onward train that is itself delayed gives the passenger more time.
        # Use the estimated departure when it is known, otherwise scheduled.
        applicable_departure = (
            to_runtime.estimated_departure
            if to_runtime.estimated_departure is not None
            else to_leg.scheduled_departure
        )

        # Conservative freshness/confidence: the weaker of the two legs.
        captured_candidates = [
            value
            for value in (from_runtime.data_captured_at, to_runtime.data_captured_at)
            if value is not None
        ]
        # One fresh leg cannot establish the freshness of the other.
        captured = min(captured_candidates) if len(captured_candidates) == 2 else None
        if to_runtime.estimated_departure is None and not to_runtime.is_cancelled:
            captured = None
        confidences = [
            value for value in (from_runtime.confidence, to_runtime.confidence) if value is not None
        ]
        provider_confidence = min(confidences) if confidences else None

        sources = {from_runtime.data_source, to_runtime.data_source}
        data_source = next(iter(sources)) if len(sources) == 1 else "mixed"
        context = ConnectionRiskContext(
            first_train_number=from_leg.train.number,
            connecting_train_number=to_leg.train.number,
            interchange_station_code=from_leg.to_station.code,
            interchange_station_name=from_leg.to_station.name,
            first_train_scheduled_arrival=from_leg.scheduled_arrival,
            first_train_estimated_arrival=from_runtime.estimated_arrival,
            connecting_scheduled_departure=applicable_departure,
            boarding_cutoff_minutes=requirements.boarding_allowance_minutes,
            platform_transfer_minutes=requirements.walking_minutes,
            transfer_source=requirements.walking_source,
            safety_buffer_minutes=float(requirements.safety_buffer_minutes),
            from_platform=from_runtime.to_platform,
            to_platform=to_runtime.from_platform,
            data_captured_at=captured,
            data_source=data_source,
            is_live=from_runtime.is_live and to_runtime.is_live,
            provider_confidence=provider_confidence,
            first_train_cancelled=from_runtime.is_cancelled,
            connecting_train_cancelled=to_runtime.is_cancelled,
            now=now,
            personalisation=personalisation,
        )
        return context, transfer

    # ------------------------------------------------------------ train detail
    def build_train_status(
        self, train: Train, service_date: date, *, now: datetime | None = None
    ) -> dict:
        now = now or datetime.now(UTC)
        timetable = self.provider.get_timetable(train.number, service_date)
        status = self.provider.get_running_status(train.number, service_date, now=now)
        if timetable is None:
            raise AppError(
                f"Train {train.number} does not run on {service_date.isoformat()}.",
                status_code=404,
                code="train_not_running",
            )
        known_status = bool(
            status
            and status.status in {TrainStatus.ON_TIME, TrainStatus.DELAYED}
            and status.delay_minutes is not None
        )
        stops = []
        for stop in timetable.stops:
            code = stop.station.code
            if known_status and status is not None:
                delay = status.delay_for_station(code)
                actual = status.stop_actual_arrivals.get(code)
                expected = status.stop_expected_arrivals.get(code)
                if status.is_live:
                    # Live expected arrivals are shown only when the provider supplied them.
                    estimated_arrival = actual or expected
                    estimated_departure = (
                        stop.scheduled_departure + timedelta(minutes=delay)
                        if stop.scheduled_departure
                        else None
                    )
                else:
                    estimated_arrival = actual or expected or (
                        stop.scheduled_arrival + timedelta(minutes=delay)
                        if stop.scheduled_arrival
                        else None
                    )
                    estimated_departure = (
                        stop.scheduled_departure + timedelta(minutes=delay)
                        if stop.scheduled_departure
                        else None
                    )
            else:
                delay = None
                estimated_arrival = None
                estimated_departure = None
            stops.append(
                {
                    "station": {
                        "id": stop.station.id,
                        "code": stop.station.code,
                        "name": stop.station.name,
                        "city": stop.station.city,
                        "state": stop.station.state,
                        "timezone": stop.station.timezone,
                        "latitude": stop.station.latitude,
                        "longitude": stop.station.longitude,
                        "platform_count": stop.station.platform_count,
                    },
                    "sequence": stop.sequence,
                    "scheduled_arrival": stop.scheduled_arrival,
                    "scheduled_departure": stop.scheduled_departure,
                    "estimated_arrival": estimated_arrival,
                    "estimated_departure": estimated_departure,
                    "delay_minutes": delay,
                    "platform": stop.platform,
                    "day_offset": stop.day_offset,
                    "distance_km": stop.distance_km,
                }
            )
        return {
            "train": train,
            "service_date": service_date,
            "timetable": timetable,
            "status": status,
            "stops": stops,
            "freshness_seconds": status.freshness_seconds(now) if status else None,
            "is_stale": status.is_stale(now) if status else True,
        }

    # ------------------------------------------------------------- alternatives
    def search_alternatives_timetables(
        self,
        origin_code: str,
        destination_code: str,
        *,
        earliest_departure: datetime,
        latest_departure: datetime,
        exclude_train_numbers: set[str] | None = None,
        limit: int = 10,
    ) -> list[Timetable]:
        return self.provider.search_services(
            origin_code,
            destination_code,
            earliest_departure=earliest_departure,
            latest_departure=latest_departure,
            exclude_train_numbers=exclude_train_numbers,
            limit=limit,
        )


def load_journey(db: Session, journey_id) -> Journey:
    journey = db.scalar(
        select(Journey)
        .where(Journey.id == journey_id)
        .options(
            selectinload(Journey.legs).selectinload(JourneyLeg.train),
            selectinload(Journey.legs).selectinload(JourneyLeg.from_station),
            selectinload(Journey.legs).selectinload(JourneyLeg.to_station),
            selectinload(Journey.analyses),
        )
    )
    if journey is None:
        from app.core.errors import NotFoundError

        raise NotFoundError("Journey not found.", code="journey_not_found")
    return journey


def station_timezone(station: Station) -> ZoneInfo:
    try:
        return ZoneInfo(station.timezone)
    except Exception:
        return ZoneInfo(settings.demo_station_timezone)


def today_in_timezone(timezone_name: str | None = None, *, now: datetime | None = None) -> date:
    """Return the current calendar date in the station/demo timezone."""
    now = now or datetime.now(UTC)
    return now.astimezone(ZoneInfo(timezone_name or settings.demo_station_timezone)).date()
