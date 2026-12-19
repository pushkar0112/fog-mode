"""Database constraints and cascade tests."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.models import Journey, JourneyLeg, Station, User


def test_station_codes_are_unique(db):
    existing = db.scalar(select(Station))
    duplicate = Station(
        code=existing.code,
        name="Duplicate",
        city="Test",
        state="Test",
        timezone="Asia/Kolkata",
    )
    db.add(duplicate)
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_deleting_journey_cascades_to_legs(db):
    user = db.scalar(select(User))
    station_a = db.scalar(select(Station).where(Station.code == "SBC"))
    station_b = db.scalar(select(Station).where(Station.code == "MAS"))
    departure = datetime.now(UTC) + timedelta(days=30)
    journey = Journey(
        user_id=user.id,
        name="Cascade test",
        travel_date=date.today() + timedelta(days=30),
        status="active",
    )
    db.add(journey)
    db.flush()
    leg = JourneyLeg(
        journey_id=journey.id,
        train_id=db.scalar(select(JourneyLeg.train_id)),
        sequence=0,
        from_station_id=station_a.id,
        to_station_id=station_b.id,
        scheduled_departure=departure,
        scheduled_arrival=departure + timedelta(hours=4),
        service_date=date.today() + timedelta(days=30),
    )
    db.add(leg)
    db.commit()
    leg_id = leg.id
    db.delete(journey)
    db.commit()
    assert db.get(JourneyLeg, leg_id) is None
