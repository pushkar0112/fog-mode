from __future__ import annotations

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Query
from sqlalchemy import func, or_, select
from sqlalchemy.orm import selectinload

from app.api.deps import CurrentUser, DbSession
from app.api.serializers import train_summary
from app.core.config import settings
from app.core.errors import AppError
from app.models import Station, Train
from app.schemas.station import StationBrief, TrainOptionListOut
from app.schemas.train import (
    ProviderHealthOut,
    TimetableStopOut,
    TrainDetailOut,
    TrainListOut,
    TrainOut,
    TrainStatusOut,
    TrainSummaryOut,
)
from app.services.train_data.service import TrainDataService, today_in_timezone

router = APIRouter(tags=["trains"])


def _get_train(db, train_id: str) -> Train:
    import uuid

    query = select(Train).options(
        selectinload(Train.source_station),
        selectinload(Train.destination_station),
    )
    try:
        identifier = uuid.UUID(train_id)
        query = query.where(Train.id == identifier)
    except ValueError:
        query = query.where(Train.number == train_id.upper())
    train = db.scalar(query)
    if train is None:
        raise AppError(
            f"Train {train_id} was not found.",
            status_code=404,
            code="train_not_found",
        )
    return train


def _next_service_date(db, train: Train, preferred: date | None = None) -> date:
    start = preferred or today_in_timezone()
    for offset in range(0, 8):
        candidate = start + timedelta(days=offset)
        if candidate.weekday() in (train.runs_on or []):
            return candidate
    raise AppError(
        f"{train.number} has no scheduled service in the next week.",
        status_code=404,
        code="train_not_running",
    )


def _stop_dicts(timetable, *, status=None) -> list[dict]:
    known_status = bool(
        status is not None
        and status.status.value in {"on_time", "delayed"}
        and status.delay_minutes is not None
    )
    stops = []
    for stop in timetable.stops:
        code = stop.station.code
        delay: int | None = None
        estimated_arrival: datetime | None = None
        estimated_departure: datetime | None = None
        if known_status and status is not None:
            delay = status.delay_for_station(code)
            if status.is_live:
                # Only show provider-supplied expected/actual arrivals for live data.
                estimated_arrival = status.stop_actual_arrivals.get(
                    code
                ) or status.stop_expected_arrivals.get(code)
            else:
                estimated_arrival = (
                    stop.scheduled_arrival + timedelta(minutes=delay)
                    if stop.scheduled_arrival
                    else None
                )
            estimated_departure = (
                stop.scheduled_departure + timedelta(minutes=delay)
                if stop.scheduled_departure
                else None
            )
        stops.append(
            {
                "station": {
                    "code": stop.station.code,
                    "name": stop.station.name,
                    "city": stop.station.city,
                },
                "station_timezone": stop.station.timezone,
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
    return stops


@router.get("/trains", response_model=TrainListOut)
def list_trains(
    db: DbSession,
    q: str = Query(default="", max_length=100),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> dict:
    filters = []
    if q.strip():
        pattern = f"%{q.strip()}%"
        filters.append(
            or_(
                Train.number.ilike(pattern),
                Train.name.ilike(pattern),
                Train.operator.ilike(pattern),
            )
        )
    total = db.scalar(select(func.count()).select_from(Train).where(*filters)) or 0
    query = (
        select(Train)
        .where(*filters)
        .options(
            selectinload(Train.source_station),
            selectinload(Train.destination_station),
        )
        .order_by(Train.number)
        .offset(offset)
        .limit(limit)
    )
    trains = db.scalars(query).all()
    return {
        "items": [TrainOut.model_validate(train_summary(train)) for train in trains],
        "total": total,
    }


@router.get("/trains/available", response_model=TrainOptionListOut)
def available_trains(
    db: DbSession,
    source: str = Query(min_length=2, max_length=10),
    destination: str = Query(min_length=2, max_length=10),
    travel_date: date = Query(alias="date"),
) -> dict:
    source = source.upper()
    destination = destination.upper()
    origin = db.scalar(select(Station).where(Station.code == source))
    if origin is None:
        raise AppError(f"Station {source} not found.", status_code=404, code="station_not_found")
    if db.scalar(select(Station.id).where(Station.code == destination)) is None:
        raise AppError(
            f"Station {destination} not found.", status_code=404, code="station_not_found"
        )

    tz = ZoneInfo(origin.timezone)
    start = datetime(travel_date.year, travel_date.month, travel_date.day, tzinfo=tz)
    end = start + timedelta(days=1)
    data_service = TrainDataService(db)
    timetables = data_service.search_alternatives_timetables(
        source,
        destination,
        earliest_departure=start,
        latest_departure=end,
        limit=50,
    )
    items: list[dict] = []
    for timetable in timetables:
        from_stop = timetable.stop_for(source)
        to_stop = timetable.stop_for(destination)
        if (
            from_stop is None
            or to_stop is None
            or from_stop.scheduled_departure is None
            or to_stop.scheduled_arrival is None
        ):
            continue
        departure = from_stop.scheduled_departure
        arrival = to_stop.scheduled_arrival
        items.append(
            {
                "train_id": timetable.train_id,
                "train_number": timetable.train_number,
                "train_name": timetable.train_name,
                "operator": timetable.operator,
                "from_station": {
                    "code": from_stop.station.code,
                    "name": from_stop.station.name,
                    "city": from_stop.station.city,
                },
                "to_station": {
                    "code": to_stop.station.code,
                    "name": to_stop.station.name,
                    "city": to_stop.station.city,
                },
                "service_date": timetable.service_date,
                "departure": departure,
                "arrival": arrival,
                "duration_minutes": int((arrival - departure).total_seconds() // 60),
                "from_platform": from_stop.platform,
                "to_platform": to_stop.platform,
                "data_source": timetable.data_source,
                "is_live": timetable.is_live,
            }
        )
    items.sort(key=lambda item: item["departure"])
    return {
        "items": items,
        "total": len(items),
        "query": {
            "source": source,
            "destination": destination,
            "date": travel_date.isoformat(),
        },
    }


@router.get("/trains/connections", response_model=TrainOptionListOut)
def connection_options(
    db: DbSession,
    user: CurrentUser,
    source: str = Query(min_length=2, max_length=10),
    destination: str = Query(min_length=2, max_length=10),
    travel_date: date = Query(alias="date"),
    incoming_platform: str | None = Query(default=None, max_length=20),
) -> dict:
    """Preview the scheduled transfer using the monitoring provider and passenger buffer."""
    result = available_trains(db, source, destination, travel_date)
    service = TrainDataService(db)
    for item in result["items"]:
        transfer = service.get_transfer_estimate(
            source.upper(), incoming_platform, item["from_platform"]
        )
        item["transfer"] = {
            "walk": transfer.minutes,
            "source": transfer.source,
            "boarding": settings.risk_boarding_cutoff_minutes,
            "safety": user.safety_buffer_minutes,
            "required": (
                transfer.minutes
                + settings.risk_boarding_cutoff_minutes
                + user.safety_buffer_minutes
                if transfer.minutes is not None
                else None
            ),
        }
    return result


@router.get("/providers/health", response_model=ProviderHealthOut)
def provider_health(db: DbSession) -> dict:
    health = TrainDataService(db).provider_health()
    return {
        "name": health.name,
        "status": health.status,
        "data_source": health.data_source,
        "is_live": health.is_live,
        "checked_at": health.checked_at,
        "latency_ms": health.latency_ms,
        "last_data_at": health.last_data_at,
        "notes": health.notes,
        "details": health.details,
    }


@router.get("/trains/{train_id}", response_model=TrainDetailOut)
def get_train(db: DbSession, train_id: str, service_date: date | None = None) -> dict:
    train = _get_train(db, train_id)
    if service_date is None:
        service_date = _next_service_date(db, train)
    timetable = TrainDataService(db).get_timetable(train.number, service_date)
    if timetable is None:
        raise AppError(
            f"{train.number} does not run on {service_date.isoformat()}.",
            status_code=404,
            code="train_not_running",
        )
    return {
        "train": TrainSummaryOut.model_validate(train_summary(train)),
        "stops": [TimetableStopOut.model_validate(stop) for stop in _stop_dicts(timetable)],
    }


@router.get("/trains/{train_id}/status", response_model=TrainStatusOut)
def train_status(db: DbSession, train_id: str, service_date: date | None = None) -> dict:
    train = _get_train(db, train_id)
    if service_date is None:
        service_date = _next_service_date(db, train)
    data_service = TrainDataService(db)
    timetable = data_service.get_timetable(train.number, service_date)
    if timetable is None:
        raise AppError(
            f"{train.number} does not run on {service_date.isoformat()}.",
            status_code=404,
            code="train_not_running",
        )
    status = data_service.provider.get_running_status(train.number, service_date)
    now = datetime.now(tz=ZoneInfo("UTC"))
    freshness = status.freshness_seconds(now) if status else None
    stops = _stop_dicts(timetable, status=status)
    is_live = status.is_live if status else False
    known_status = bool(
        status is not None
        and status.status.value in {"on_time", "delayed"}
        and status.delay_minutes is not None
    )
    current_station = None
    current_name = status.current_station_name if status else None
    if status and status.current_station_code:
        current = timetable.stop_for(status.current_station_code)
        if current:
            current_name = current.station.name
            current_station = StationBrief(
                code=current.station.code,
                name=current.station.name,
                city=current.station.city,
            )
    next_station = None
    next_name = status.next_station_name if status else None
    if status and status.next_station_code:
        upcoming = timetable.stop_for(status.next_station_code)
        if upcoming:
            next_name = upcoming.station.name
            next_station = StationBrief(
                code=upcoming.station.code,
                name=upcoming.station.name,
                city=upcoming.station.city,
            )
    return {
        "train": TrainSummaryOut.model_validate(train_summary(train)),
        "service_date": service_date,
        "status": status.status.value if status else "unknown",
        "delay_minutes": (status.delay_minutes if known_status and status is not None else None),
        "captured_at": status.captured_at if status else None,
        "data_source": (
            status.data_source
            if status
            else (
                "simulated" if data_service.provider.data_source == "simulated" else "unavailable"
            )
        ),
        "is_live": is_live,
        "confidence": status.confidence if status else None,
        "freshness_seconds": round(freshness, 1) if freshness is not None else None,
        "is_stale": status.is_stale(now) if status else True,
        "stale_after_seconds": status.stale_after_seconds if status else None,
        "current_station": current_station,
        "current_station_code": status.current_station_code if status else None,
        "current_station_name": current_name,
        "next_station": next_station,
        "next_station_code": status.next_station_code if status else None,
        "next_station_name": next_name,
        "expected_arrival": status.expected_arrival if status else None,
        "actual_arrival": status.actual_arrival if status else None,
        "platform": status.platform if status else None,
        "fetched_at": status.fetched_at if status else None,
        "source_updated_at": status.source_updated_at if status else None,
        "note": status.note if status else "Train data unavailable.",
        "simulated": not is_live,
        "stops": [TimetableStopOut.model_validate(stop) for stop in stops],
        "data_quality": {
            "source": status.data_source if status else "unavailable",
            "is_live": is_live,
            "confidence": status.confidence if status else None,
            "freshness_seconds": round(freshness, 1) if freshness is not None else None,
            "is_stale": status.is_stale(now) if status else True,
            "simulated": not is_live,
            "note": (
                "Simulated demonstration status. Not live railway data."
                if not is_live
                else "Live provider status."
            ),
        },
    }
