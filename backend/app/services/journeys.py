"""Journey creation, validation and lifecycle services."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, selectinload

from app.core.config import settings
from app.core.errors import AppError, ConflictError, NotFoundError
from app.models import (
    ConnectionAnalysis,
    Journey,
    JourneyLeg,
    Station,
    Train,
    TrainStop,
    User,
)
from app.schemas.journey import JourneyCreate, JourneyLegCreate, JourneyUpdate
from app.services.monitor import RefreshResult, refresh_journey
from app.services.notifications.service import NotificationService
from app.services.train_data.service import (
    TrainDataService,
    ensure_timetable_train,
    today_in_timezone,
)


def _station_by_code(db: Session, code: str) -> Station:
    station = db.scalar(select(Station).where(Station.code == code.upper()))
    if station is None:
        raise AppError(
            f"Station {code.upper()} was not found.",
            status_code=404,
            code="station_not_found",
            details={"station_code": code.upper()},
        )
    return station


def _train_by_number(db: Session, number: str) -> Train:
    train = db.scalar(
        select(Train)
        .where(Train.number == number.upper())
        .options(
            selectinload(Train.stops).selectinload(TrainStop.station),
            selectinload(Train.source_station),
            selectinload(Train.destination_station),
        )
    )
    if train is None:
        raise AppError(
            f"Train {number.upper()} was not found in the demonstration timetable.",
            status_code=404,
            code="train_not_found",
            details={"train_number": number.upper()},
        )
    return train


def _timetable_for_missing_train(
    db: Session,
    data_service: TrainDataService,
    train_number: str,
    from_station: Station,
    to_station: Station,
    travel_date: date,
) -> tuple[Train, date] | None:
    """Resolve a live-provider train that is not yet in the local catalogue.

    Live providers can return trains that were never seeded locally. The timetable
    is the source of truth for the service date and route, so resolve it before
    creating the journey and persist a local train record for foreign keys.
    """
    found_other_date = False
    for day_offset in range(0, 4):
        service_date = travel_date - timedelta(days=day_offset)
        timetable = data_service.get_timetable(train_number, service_date)
        if timetable is None:
            continue
        from_stop = timetable.stop_for(from_station.code)
        to_stop = timetable.stop_for(to_station.code)
        if (
            from_stop is None
            or to_stop is None
            or from_stop.sequence >= to_stop.sequence
            or from_stop.scheduled_departure is None
            or to_stop.scheduled_arrival is None
        ):
            continue
        found_other_date = True
        if from_stop.scheduled_departure.date() != travel_date:
            continue
        train = ensure_timetable_train(db, timetable)
        return train, service_date
    if found_other_date:
        raise AppError(
            f"{train_number} does not serve {from_station.code} → {to_station.code} "
            f"on {travel_date.isoformat()}.",
            status_code=422,
            code="train_not_running",
            details={"service_date": travel_date.isoformat()},
        )
    raise AppError(
        f"Train {train_number.upper()} was not found in the timetable provider.",
        status_code=404,
        code="train_not_found",
        details={"train_number": train_number.upper()},
    )


def build_legs(
    db: Session,
    data_service: TrainDataService,
    specs: list[JourneyLegCreate],
    travel_date: date,
) -> list[JourneyLeg]:
    """Resolve train/station selections into concrete dated journey legs."""
    legs: list[JourneyLeg] = []
    for sequence, spec in enumerate(specs):
        train = db.scalar(
            select(Train)
            .where(Train.number == spec.train_number.upper())
            .options(
                selectinload(Train.stops).selectinload(TrainStop.station),
                selectinload(Train.source_station),
                selectinload(Train.destination_station),
            )
        )
        from_station = _station_by_code(db, spec.from_station_code)
        to_station = _station_by_code(db, spec.to_station_code)

        if train is not None:
            from_stop = next(
                (stop for stop in train.stops if stop.station_id == from_station.id), None
            )
            to_stop = next((stop for stop in train.stops if stop.station_id == to_station.id), None)
            if from_stop is None or to_stop is None:
                raise AppError(
                    f"{train.number} does not serve both {from_station.code} "
                    f"and {to_station.code}.",
                    status_code=422,
                    code="invalid_route",
                    details={
                        "train_number": train.number,
                        "from_station": from_station.code,
                        "to_station": to_station.code,
                    },
                )
            if from_stop.sequence >= to_stop.sequence:
                raise AppError(
                    f"On {train.number}, {from_station.code} occurs after {to_station.code}.",
                    status_code=422,
                    code="invalid_leg_direction",
                )
            service_date = travel_date - timedelta(days=from_stop.day_offset)
            timetable = data_service.get_timetable(train.number, service_date)
            if timetable is None:
                raise AppError(
                    f"{train.number} does not run on {service_date.strftime('%d %b %Y')}.",
                    status_code=422,
                    code="train_not_running",
                    details={"service_date": service_date.isoformat()},
                )
        else:
            resolved = _timetable_for_missing_train(
                db,
                data_service,
                spec.train_number,
                from_station,
                to_station,
                travel_date,
            )
            if resolved is None:
                raise AppError(
                    f"Train {spec.train_number.upper()} was not found in the timetable provider.",
                    status_code=404,
                    code="train_not_found",
                )
            train, service_date = resolved
            timetable = data_service.get_timetable(train.number, service_date)
            if timetable is None:
                raise AppError(
                    f"{train.number} does not run on {service_date.strftime('%d %b %Y')}.",
                    status_code=422,
                    code="train_not_running",
                    details={"service_date": service_date.isoformat()},
                )

        timetable_from = timetable.stop_for(from_station.code)
        timetable_to = timetable.stop_for(to_station.code)
        if (
            timetable_from is None
            or timetable_to is None
            or timetable_from.scheduled_departure is None
            or timetable_to.scheduled_arrival is None
        ):
            raise AppError(
                "The timetable is incomplete for the selected stations.",
                status_code=422,
                code="incomplete_timetable",
            )
        if timetable_from.scheduled_departure.date() != travel_date:
            raise AppError(
                f"The boarding date for {train.number} at {from_station.code} is "
                f"{timetable_from.scheduled_departure.date().isoformat()}, not "
                f"{travel_date.isoformat()}.",
                status_code=422,
                code="boarding_date_mismatch",
            )
        if timetable_to.scheduled_arrival <= timetable_from.scheduled_departure:
            raise AppError(
                "The arrival time must be after the departure time.",
                status_code=422,
                code="invalid_schedule",
            )

        if legs:
            previous = legs[-1]
            if previous.to_station_id != from_station.id:
                raise AppError(
                    f"Legs must connect at the same station: expected {previous.to_station.code}, "
                    f"got {from_station.code}.",
                    status_code=422,
                    code="legs_do_not_connect",
                )
            if previous.scheduled_arrival >= timetable_from.scheduled_departure:
                raise ConflictError(
                    f"The connection at {from_station.code} departs before the previous train "
                    "is scheduled to arrive. Adjust the trains or travel date.",
                    code="impossible_schedule",
                )

        legs.append(
            JourneyLeg(
                train_id=train.id,
                sequence=sequence,
                from_station_id=from_station.id,
                to_station_id=to_station.id,
                scheduled_departure=timetable_from.scheduled_departure,
                scheduled_arrival=timetable_to.scheduled_arrival,
                service_date=service_date,
            )
        )
    return legs


def create_journey(
    db: Session,
    user: User,
    payload: JourneyCreate,
    *,
    now: datetime | None = None,
) -> tuple[Journey, RefreshResult]:
    now = now or datetime.now(UTC)
    if payload.travel_date < today_in_timezone():
        raise AppError(
            "Travel date cannot be in the past.",
            status_code=422,
            code="travel_date_in_past",
            details={"travel_date": payload.travel_date.isoformat()},
        )

    data_service = TrainDataService(db)
    legs = build_legs(db, data_service, payload.legs, payload.travel_date)

    journey = Journey(
        user_id=user.id,
        name=payload.name.strip(),
        travel_date=payload.travel_date,
        status="active",
        notes=payload.notes,
    )
    db.add(journey)
    db.flush()

    for leg in legs:
        leg.journey_id = journey.id
        db.add(leg)
    db.flush()

    db.refresh(journey)
    NotificationService(db).journey_started(user, journey)

    result = refresh_journey(db, journey, user=user, now=now, notify=True, commit=False)
    db.commit()
    db.refresh(journey)
    return journey, result


def update_journey(
    db: Session,
    journey: Journey,
    payload: JourneyUpdate,
    *,
    now: datetime | None = None,
) -> tuple[Journey, RefreshResult | None]:
    now = now or datetime.now(UTC)
    rebuild = payload.legs is not None or payload.travel_date is not None

    if payload.name is not None:
        journey.name = payload.name.strip()
    if payload.status is not None:
        journey.status = payload.status
    if payload.notes is not None:
        journey.notes = payload.notes
    if payload.travel_date is not None:
        if payload.travel_date < today_in_timezone():
            raise AppError(
                "Travel date cannot be in the past.",
                status_code=422,
                code="travel_date_in_past",
            )
        journey.travel_date = payload.travel_date

    result: RefreshResult | None = None
    if rebuild:
        new_travel_date = payload.travel_date or journey.travel_date
        if payload.legs is not None:
            specs = payload.legs
        else:
            specs = [
                JourneyLegCreate(
                    train_number=leg.train.number,
                    from_station_code=leg.from_station.code,
                    to_station_code=leg.to_station.code,
                )
                for leg in sorted(journey.legs, key=lambda item: item.sequence)
            ]

        data_service = TrainDataService(db)
        new_legs = build_legs(db, data_service, specs, new_travel_date)

        # Remove previous analyses/legs, then rebuild.
        db.execute(delete(ConnectionAnalysis).where(ConnectionAnalysis.journey_id == journey.id))
        db.execute(delete(JourneyLeg).where(JourneyLeg.journey_id == journey.id))
        db.flush()
        db.expire(journey, ["legs", "analyses"])
        db.refresh(journey)

        for leg in new_legs:
            leg.journey_id = journey.id
            db.add(leg)
        db.flush()
        db.refresh(journey)
        result = refresh_journey(db, journey, user=journey.user, now=now, commit=False)

    db.commit()
    db.refresh(journey)
    return journey, result


def delete_journey(db: Session, journey: Journey) -> None:
    db.delete(journey)
    db.commit()


def get_journey(db: Session, journey_id) -> Journey:
    journey = db.scalar(
        select(Journey)
        .where(Journey.id == journey_id)
        .options(
            selectinload(Journey.user),
            selectinload(Journey.legs).selectinload(JourneyLeg.train),
            selectinload(Journey.legs).selectinload(JourneyLeg.from_station),
            selectinload(Journey.legs).selectinload(JourneyLeg.to_station),
        )
    )
    if journey is None:
        raise NotFoundError("Journey not found.", code="journey_not_found")
    return journey


def list_journeys(
    db: Session, user: User, *, status: str | None = None, limit: int = 50
) -> list[Journey]:
    query = (
        select(Journey)
        .where(Journey.user_id == user.id)
        .options(
            selectinload(Journey.legs).selectinload(JourneyLeg.train),
            selectinload(Journey.legs).selectinload(JourneyLeg.from_station),
            selectinload(Journey.legs).selectinload(JourneyLeg.to_station),
        )
        .order_by(Journey.travel_date.asc(), Journey.created_at.desc())
        .limit(limit)
    )
    if status:
        query = query.where(Journey.status == status)
    return list(db.scalars(query).all())


def ensure_demo_user(db: Session) -> User:
    user = db.scalar(select(User).where(User.email == settings.demo_user_email))
    if user is None:
        user = User(
            email=settings.demo_user_email,
            full_name=settings.demo_user_name,
            is_demo=True,
            safety_buffer_minutes=int(settings.risk_safety_buffer_minutes),
        )
        db.add(user)
        db.commit()
        db.refresh(user)
    return user
