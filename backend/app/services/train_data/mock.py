"""Simulated train-data provider backed by seeded demonstration timetables.

This provider is deliberately explicit that its data is not live. Timetables
are fictional demonstration services and running status comes from operator
simulation controls stored in the database.
"""

from __future__ import annotations

import time
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.core.config import settings
from app.core.constants import DataSource, TrainStatus
from app.models import Station, Train, TrainStatusSnapshot, TrainStop
from app.services.train_data.base import TrainDataProvider
from app.services.train_data.types import (
    ProviderHealth,
    RunningStatus,
    StationInfo,
    Timetable,
    TimetableStop,
    TransferEstimate,
)


def station_info(station: Station) -> StationInfo:
    return StationInfo(
        id=station.id,
        code=station.code,
        name=station.name,
        city=station.city,
        state=station.state,
        timezone=station.timezone,
        latitude=station.latitude,
        longitude=station.longitude,
        platform_count=station.platform_count,
    )


class MockTrainDataProvider(TrainDataProvider):
    name = "mock-simulation"
    data_source = DataSource.SIMULATED.value
    is_live = False

    def __init__(self, db: Session) -> None:
        self.db = db
        self._trains_full: dict[str, Train | None] = {}
        self._trains_simple: dict[str, Train | None] = {}

    # ------------------------------------------------------------------ health
    def health(self) -> ProviderHealth:
        started = time.perf_counter()
        train_count = self.db.scalar(select(func.count()).select_from(Train)) or 0
        station_count = self.db.scalar(select(func.count()).select_from(Station)) or 0
        last_data_at = self.db.scalar(
            select(func.max(TrainStatusSnapshot.captured_at)).where(
                TrainStatusSnapshot.data_source == DataSource.SIMULATED.value
            )
        )
        latency = round((time.perf_counter() - started) * 1000, 2)
        return ProviderHealth(
            name=self.name,
            status="ok" if train_count else "degraded",
            data_source=self.data_source,
            is_live=False,
            checked_at=datetime.now(UTC),
            latency_ms=latency,
            last_data_at=last_data_at,
            notes=(
                "Simulated demonstration feed. Timetables are fictional and delays are "
                "controlled locally; this is not live railway data."
                if train_count
                else "No demonstration timetable loaded. Run the seed script."
            ),
            details={"trains": train_count, "stations": station_count},
        )

    # ---------------------------------------------------------------- stations
    def get_station(self, code: str) -> StationInfo | None:
        station = self.db.scalar(select(Station).where(Station.code == code.upper()))
        return station_info(station) if station else None

    def search_stations(self, query: str, limit: int = 20) -> list[StationInfo]:
        if not query.strip():
            stations = self.db.scalars(select(Station).order_by(Station.name).limit(limit)).all()
            return [station_info(s) for s in stations]
        pattern = f"%{query.strip()}%"
        stations = self.db.scalars(
            select(Station)
            .where(
                or_(
                    Station.code.ilike(pattern),
                    Station.name.ilike(pattern),
                    Station.city.ilike(pattern),
                )
            )
            .order_by(Station.name)
            .limit(limit)
        ).all()
        return [station_info(s) for s in stations]

    # --------------------------------------------------------------- timetable
    def _train_query(self):
        return select(Train).options(selectinload(Train.stops).selectinload(TrainStop.station))

    def _load_full_train(self, train_number: str) -> Train | None:
        key = train_number.upper()
        if key not in self._trains_full:
            self._trains_full[key] = self.db.scalar(
                self._train_query().where(Train.number == key)
            )
        return self._trains_full[key]

    def _load_simple_train(self, train_number: str) -> Train | None:
        key = train_number.upper()
        if key in self._trains_full:
            return self._trains_full[key]
        if key not in self._trains_simple:
            self._trains_simple[key] = self.db.scalar(
                select(Train).where(Train.number == key)
            )
        return self._trains_simple[key]

    def get_timetable(self, train_number: str, service_date: date) -> Timetable | None:
        train = self._load_full_train(train_number)
        if train is None or service_date.weekday() not in (train.runs_on or []):
            return None
        return self._build_timetable(train, service_date)

    def _build_timetable(self, train: Train, service_date: date) -> Timetable:
        stops: list[TimetableStop] = []
        for stop in sorted(train.stops, key=lambda item: item.sequence):
            tz = ZoneInfo(stop.station.timezone)
            local_day = service_date + timedelta(days=stop.day_offset)
            midnight = datetime(local_day.year, local_day.month, local_day.day, tzinfo=tz)
            arrival = (
                midnight + timedelta(minutes=stop.arrival_offset_minutes)
                if stop.arrival_offset_minutes is not None
                else None
            )
            departure = (
                midnight + timedelta(minutes=stop.departure_offset_minutes)
                if stop.departure_offset_minutes is not None
                else None
            )
            stops.append(
                TimetableStop(
                    station=station_info(stop.station),
                    sequence=stop.sequence,
                    scheduled_arrival=arrival,
                    scheduled_departure=departure,
                    platform=stop.platform,
                    day_offset=stop.day_offset,
                    distance_km=stop.distance_km,
                )
            )
        return Timetable(
            train_id=train.id,
            train_number=train.number,
            train_name=train.name,
            operator=train.operator,
            service_date=service_date,
            source_code=train.source_station.code if train.source_station else "",
            destination_code=train.destination_station.code if train.destination_station else "",
            stops=tuple(stops),
            data_source=train.data_source,
            is_live=False,
        )

    def search_services(
        self,
        origin_code: str,
        destination_code: str,
        *,
        earliest_departure: datetime,
        latest_departure: datetime,
        exclude_train_numbers: set[str] | None = None,
        limit: int = 10,
    ) -> list[Timetable]:
        origin_code = origin_code.upper()
        destination_code = destination_code.upper()
        if origin_code == destination_code:
            return []

        trains = self.db.scalars(self._train_query()).all()
        excluded = {number.upper() for number in (exclude_train_numbers or set())}
        results: list[Timetable] = []

        # Search service dates around the requested window so trains crossing
        # midnight or departing after 00:00 are included.
        first_date = earliest_departure.date() - timedelta(days=2)
        last_date = latest_departure.date() + timedelta(days=2)
        candidate_date = first_date
        while candidate_date <= last_date:
            for train in trains:
                if train.number.upper() in excluded:
                    continue
                if candidate_date.weekday() not in (train.runs_on or []):
                    continue
                timetable = self._build_timetable(train, candidate_date)
                origin_stop = timetable.stop_for(origin_code)
                destination_stop = timetable.stop_for(destination_code)
                if (
                    origin_stop is None
                    or destination_stop is None
                    or origin_stop.sequence >= destination_stop.sequence
                    or origin_stop.scheduled_departure is None
                    or destination_stop.scheduled_arrival is None
                ):
                    continue
                departure = origin_stop.scheduled_departure
                if not (earliest_departure <= departure <= latest_departure):
                    continue
                results.append(timetable)
            candidate_date += timedelta(days=1)

        results.sort(
            key=lambda timetable: (
                timetable.stop_for(origin_code).scheduled_departure  # type: ignore[union-attr]
                if timetable.stop_for(origin_code)
                else datetime.max.replace(tzinfo=UTC)
            )
        )
        return results[:limit]

    # ----------------------------------------------------------- running status
    def get_running_status(
        self, train_number: str, service_date: date, *, now: datetime | None = None
    ) -> RunningStatus | None:
        now = now or datetime.now(UTC)
        train = self._load_simple_train(train_number)
        if train is None:
            return None

        snapshot = self.db.scalar(
            select(TrainStatusSnapshot)
            .where(
                TrainStatusSnapshot.train_id == train.id,
                TrainStatusSnapshot.service_date == service_date,
            )
            .order_by(TrainStatusSnapshot.captured_at.desc())
            .limit(1)
        )
        if snapshot is None:
            # Honest simulated baseline: no delay has been injected yet. This is
            # clearly flagged as simulated and is not presented as live data.
            return RunningStatus(
                train_number=train.number,
                service_date=service_date,
                status=TrainStatus.ON_TIME,
                delay_minutes=0,
                captured_at=now,
                confidence=0.9,
                data_source=DataSource.SIMULATED.value,
                is_live=False,
                stale_after_seconds=settings.risk_stale_data_seconds,
                note="Simulated baseline: no delay has been injected for this service.",
            )

        return RunningStatus(
            train_number=train.number,
            service_date=service_date,
            status=TrainStatus(snapshot.status),
            delay_minutes=snapshot.delay_minutes,
            captured_at=snapshot.captured_at,
            confidence=snapshot.confidence,
            data_source=snapshot.data_source,
            is_live=snapshot.is_live,
            stale_after_seconds=snapshot.stale_after_seconds,
            current_station_code=snapshot.current_station.code
            if snapshot.current_station
            else None,
            note=snapshot.note,
            stop_delays=snapshot.stop_delays or {},
        )

    # ---------------------------------------------------------------- transfer
    def get_transfer_estimate(
        self,
        station_code: str,
        from_platform: str | None,
        to_platform: str | None,
    ) -> TransferEstimate:
        station = self.db.scalar(select(Station).where(Station.code == station_code.upper()))
        if station is None:
            return TransferEstimate(
                minutes=None,
                source="unknown_station",
                from_platform=from_platform,
                to_platform=to_platform,
                platforms_known=False,
                note=f"No station data for {station_code}.",
            )

        platforms_known = bool(from_platform and to_platform)
        if platforms_known and station.platform_transfer_matrix:
            matrix = station.platform_transfer_matrix
            key = f"{from_platform}-{to_platform}"
            reverse = f"{to_platform}-{from_platform}"
            if key in matrix or reverse in matrix:
                minutes = float(matrix.get(key, matrix.get(reverse, 0)))
                return TransferEstimate(
                    minutes=max(minutes, station.minimum_transfer_minutes),
                    source="platform_matrix",
                    from_platform=from_platform,
                    to_platform=to_platform,
                    platforms_known=True,
                    note="Estimated from the station platform transfer matrix.",
                )

        return TransferEstimate(
            minutes=float(max(station.default_transfer_minutes, station.minimum_transfer_minutes)),
            source=(
                "station_default_known_platforms"
                if platforms_known
                else "station_default_unknown_platform"
            ),
            from_platform=from_platform,
            to_platform=to_platform,
            platforms_known=platforms_known,
            note=(
                "Platform information is incomplete; using the station-level transfer "
                "estimate rather than assuming zero minutes."
                if not platforms_known
                else "No platform-pair rule matched; using the station-level transfer estimate."
            ),
        )
