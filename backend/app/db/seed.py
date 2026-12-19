"""Seed clearly-labelled simulated demonstration data.

Run from the backend directory:
    python -m app.db.seed

The seed is idempotent: it refreshes the fictional timetable and recreates the
four demo journeys for the local demo passenger.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.constants import DataSource, TrainStatus
from app.db.session import SessionLocal
from app.models import (
    Journey,
    Notification,
    Station,
    Train,
    TrainStatusSnapshot,
    TrainStop,
    TransferProfile,
    User,
)
from app.schemas.journey import JourneyCreate, JourneyLegCreate
from app.services.journeys import create_journey, ensure_demo_user
from app.services.monitor import refresh_journey
from app.services.notifications.service import NotificationService

STATIONS = [
    {
        "code": "SBC",
        "name": "KSR Bengaluru City Junction",
        "city": "Bengaluru",
        "state": "Karnataka",
        "platform_count": 10,
        "default_transfer_minutes": 12,
        "minimum_transfer_minutes": 6,
        "latitude": 12.9767,
        "longitude": 77.5713,
    },
    {
        "code": "BNC",
        "name": "Bengaluru Cantonment",
        "city": "Bengaluru",
        "state": "Karnataka",
        "platform_count": 4,
        "default_transfer_minutes": 8,
        "minimum_transfer_minutes": 4,
        "latitude": 12.9930,
        "longitude": 77.5980,
    },
    {
        "code": "KPD",
        "name": "Katpadi Junction",
        "city": "Vellore",
        "state": "Tamil Nadu",
        "platform_count": 5,
        "default_transfer_minutes": 10,
        "minimum_transfer_minutes": 5,
        "latitude": 12.9716,
        "longitude": 79.1378,
    },
    {
        "code": "MAS",
        "name": "MGR Chennai Central",
        "city": "Chennai",
        "state": "Tamil Nadu",
        "platform_count": 12,
        "default_transfer_minutes": 12,
        "minimum_transfer_minutes": 6,
        "platform_transfer_matrix": {
            "1-2": 6,
            "1-3": 8,
            "1-4": 10,
            "2-3": 5,
            "2-4": 7,
            "3-4": 4,
            "5-6": 5,
            "5-7": 8,
            "6-7": 4,
            "8-3": 12,
            "8-5": 14,
            "8-4": 13,
        },
        "latitude": 13.0827,
        "longitude": 80.2757,
    },
    {
        "code": "NLR",
        "name": "Nellore",
        "city": "Nellore",
        "state": "Andhra Pradesh",
        "platform_count": 4,
        "default_transfer_minutes": 9,
        "minimum_transfer_minutes": 4,
        "latitude": 14.4426,
        "longitude": 79.9865,
    },
    {
        "code": "BZA",
        "name": "Vijayawada Junction",
        "city": "Vijayawada",
        "state": "Andhra Pradesh",
        "platform_count": 10,
        "default_transfer_minutes": 10,
        "minimum_transfer_minutes": 5,
        "platform_transfer_matrix": {
            "1-2": 5,
            "1-3": 7,
            "2-3": 4,
            "4-5": 5,
            "5-6": 4,
            "5-7": 7,
        },
        "latitude": 16.5062,
        "longitude": 80.6480,
    },
    {
        "code": "GDR",
        "name": "Gudur Junction",
        "city": "Gudur",
        "state": "Andhra Pradesh",
        "platform_count": 5,
        "default_transfer_minutes": 9,
        "minimum_transfer_minutes": 4,
        "latitude": 14.1425,
        "longitude": 79.8520,
    },
    {
        "code": "TPTY",
        "name": "Tirupati Main",
        "city": "Tirupati",
        "state": "Andhra Pradesh",
        "platform_count": 5,
        "default_transfer_minutes": 10,
        "minimum_transfer_minutes": 5,
        "latitude": 13.6288,
        "longitude": 79.4192,
    },
    {
        "code": "VSKP",
        "name": "Visakhapatnam Junction",
        "city": "Visakhapatnam",
        "state": "Andhra Pradesh",
        "platform_count": 8,
        "default_transfer_minutes": 12,
        "minimum_transfer_minutes": 5,
        "latitude": 17.6868,
        "longitude": 83.2185,
    },
    {
        "code": "SC",
        "name": "Secunderabad Junction",
        "city": "Hyderabad",
        "state": "Telangana",
        "platform_count": 10,
        "default_transfer_minutes": 12,
        "minimum_transfer_minutes": 6,
        "latitude": 17.4399,
        "longitude": 78.5015,
    },
]

# (station code, arrival offset from local midnight, departure offset, day offset,
#  platform, distance km). Offsets are minutes; service runs daily.
TRAINS = [
    {
        "number": "FM1001",
        "name": "Eastern Ghats Express",
        "source": "SBC",
        "destination": "MAS",
        "stops": [
            ("SBC", None, 360, 0, "6", 0),
            ("BNC", 382, 384, 0, "2", 8),
            ("KPD", 550, 555, 0, "3", 230),
            ("MAS", 690, None, 0, "8", 360),
        ],
    },
    {
        "number": "FM1002",
        "name": "Kaveri Delta Express",
        "source": "SBC",
        "destination": "MAS",
        "stops": [
            ("SBC", None, 810, 0, "7", 0),
            ("KPD", 990, 995, 0, "2", 230),
            ("MAS", 1145, None, 0, "9", 360),
        ],
    },
    {
        "number": "FM2001",
        "name": "Krishna Delta Express",
        "source": "MAS",
        "destination": "BZA",
        "stops": [
            ("MAS", None, 780, 0, "3", 0),
            ("NLR", 970, 972, 0, "2", 175),
            ("BZA", 1170, None, 0, "5", 430),
        ],
    },
    {
        "number": "FM2002",
        "name": "Godavari Link Express",
        "source": "MAS",
        "destination": "BZA",
        "stops": [
            ("MAS", None, 990, 0, "5", 0),
            ("GDR", 1145, 1147, 0, "3", 140),
            ("BZA", 1370, None, 0, "7", 430),
        ],
    },
    {
        "number": "FM2003",
        "name": "Coastal Night Express",
        "source": "MAS",
        "destination": "BZA",
        "stops": [
            ("MAS", None, 1215, 0, "1", 0),
            ("NLR", 1390, 1392, 0, "1", 175),
            ("BZA", 140, None, 1, "2", 430),
        ],
    },
    {
        "number": "FM2004",
        "name": "Morning Coast Express",
        "source": "MAS",
        "destination": "BZA",
        "stops": [
            ("MAS", None, 660, 0, "2", 0),
            ("BZA", 1025, None, 0, "1", 430),
        ],
    },
    {
        "number": "FM2005",
        "name": "Bay Link Express",
        "source": "MAS",
        "destination": "BZA",
        "stops": [
            ("MAS", None, 855, 0, "4", 0),
            ("GDR", 1035, 1037, 0, "2", 140),
            ("BZA", 1235, None, 0, "6", 430),
        ],
    },
    {
        "number": "FM4001",
        "name": "Coromandel Coast Express",
        "source": "MAS",
        "destination": "BZA",
        "stops": [
            ("MAS", None, 1080, 0, "7", 0),
            ("GDR", 1235, 1237, 0, "4", 140),
            ("BZA", 10, None, 1, "8", 430),
        ],
    },
    {
        "number": "FM3001",
        "name": "Godavari Return Express",
        "source": "BZA",
        "destination": "MAS",
        "stops": [
            ("BZA", None, 420, 0, "3", 0),
            ("NLR", 615, 617, 0, "3", 255),
            ("MAS", 795, None, 0, "6", 430),
        ],
    },
    {
        "number": "FM3002",
        "name": "Delta Return Express",
        "source": "BZA",
        "destination": "MAS",
        "stops": [
            ("BZA", None, 1080, 0, "4", 0),
            ("GDR", 1290, 1292, 0, "1", 290),
            ("MAS", 15, None, 1, "9", 430),
        ],
    },
]


def today_ist() -> date:
    return datetime.now(ZoneInfo(settings.demo_station_timezone)).date()


def upsert_stations(db: Session) -> dict[str, Station]:
    stations: dict[str, Station] = {}
    for data in STATIONS:
        station = db.scalar(select(Station).where(Station.code == data["code"]))
        if station is None:
            station = Station(
                code=data["code"],
                name=data["name"],
                city=data["city"],
                state=data["state"],
                timezone=settings.demo_station_timezone,
                latitude=data.get("latitude"),
                longitude=data.get("longitude"),
                platform_count=data.get("platform_count"),
                minimum_transfer_minutes=data.get("minimum_transfer_minutes", 5),
                default_transfer_minutes=data.get("default_transfer_minutes", 12),
                platform_transfer_matrix=data.get("platform_transfer_matrix"),
                is_demo=True,
            )
            db.add(station)
        else:
            station.name = data["name"]
            station.city = data["city"]
            station.state = data["state"]
            station.latitude = data.get("latitude")
            station.longitude = data.get("longitude")
            station.platform_count = data.get("platform_count")
            station.minimum_transfer_minutes = data.get("minimum_transfer_minutes", 5)
            station.default_transfer_minutes = data.get("default_transfer_minutes", 12)
            station.platform_transfer_matrix = data.get("platform_transfer_matrix")
        stations[data["code"]] = station
    db.flush()
    return stations


def upsert_trains(db: Session, stations: dict[str, Station]) -> list[Train]:
    trains: list[Train] = []
    for data in TRAINS:
        train = db.scalar(select(Train).where(Train.number == data["number"]))
        if train is None:
            train = Train(
                number=data["number"],
                name=data["name"],
                operator="Fog Mode Demo Rail",
                source_station_id=stations[data["source"]].id,
                destination_station_id=stations[data["destination"]].id,
                runs_on=list(range(7)),
                data_source=DataSource.SIMULATED.value,
                is_demo=True,
            )
            db.add(train)
            db.flush()
        else:
            train.name = data["name"]
            train.source_station_id = stations[data["source"]].id
            train.destination_station_id = stations[data["destination"]].id
            train.runs_on = list(range(7))
            train.data_source = DataSource.SIMULATED.value
            train.is_demo = True

        db.execute(delete(TrainStop).where(TrainStop.train_id == train.id))
        db.flush()
        for sequence, (code, arrival, departure, day_offset, platform, distance) in enumerate(
            data["stops"]
        ):
            db.add(
                TrainStop(
                    train_id=train.id,
                    station_id=stations[code].id,
                    sequence=sequence,
                    arrival_offset_minutes=arrival,
                    departure_offset_minutes=departure,
                    day_offset=day_offset,
                    platform=platform,
                    distance_km=distance,
                )
            )
        db.flush()
        trains.append(train)
    return trains


def ensure_demo_profiles(db: Session, user: User) -> list[TransferProfile]:
    """Create two editable demo transfer profiles (neither is the default)."""
    definitions = [
        {
            "name": "Passenger A · Standard transfer",
            "profile_type": "individual",
            "walking_minutes": 12,
            "boarding_allowance_minutes": 10,
            "safety_buffer_minutes": 8,
            "notes": "Demo profile A: 12 min walking requirement. Edit any value.",
        },
        {
            "name": "Passenger B · Slower walk with luggage",
            "profile_type": "heavy_luggage",
            "walking_minutes": 30,
            "boarding_allowance_minutes": 10,
            "safety_buffer_minutes": 8,
            "heavy_luggage": True,
            "notes": "Demo profile B: 30 min walking requirement with heavy luggage.",
        },
    ]
    profiles: list[TransferProfile] = []
    for definition in definitions:
        existing = db.scalar(
            select(TransferProfile).where(
                TransferProfile.user_id == user.id,
                TransferProfile.name == definition["name"],
            )
        )
        if existing is None:
            existing = TransferProfile(user_id=user.id, **definition)
            db.add(existing)
        profiles.append(existing)
    db.commit()
    for profile in profiles:
        db.refresh(profile)
    return profiles


def clear_demo_state(db: Session, user: User, trains: list[Train]) -> None:
    db.execute(delete(Notification).where(Notification.user_id == user.id))
    db.execute(delete(Journey).where(Journey.user_id == user.id))
    train_ids = [train.id for train in trains]
    if train_ids:
        db.execute(delete(TrainStatusSnapshot).where(TrainStatusSnapshot.train_id.in_(train_ids)))
    db.commit()


def apply_scenario_delay(
    db: Session,
    user: User,
    journey: Journey,
    *,
    delay_minutes: int,
    scenario: str,
    now: datetime,
) -> None:
    legs = sorted(journey.legs, key=lambda leg: leg.sequence)
    first_leg = legs[0]
    db.add(
        TrainStatusSnapshot(
            train_id=first_leg.train_id,
            service_date=first_leg.service_date,
            captured_at=now,
            delay_minutes=delay_minutes,
            status=(TrainStatus.ON_TIME.value if delay_minutes == 0 else TrainStatus.DELAYED.value),
            confidence=0.9,
            data_source=DataSource.SIMULATED.value,
            is_live=False,
            stale_after_seconds=settings.risk_stale_data_seconds,
            note=f"Seeded demo scenario {scenario}. Simulated running status.",
        )
    )
    db.flush()
    result = refresh_journey(db, journey, user=user, now=now, notify=True, commit=False)
    if delay_minutes > 0:
        NotificationService(db).notify_delay_increase(
            user,
            journey,
            first_leg,
            old_delay=0,
            new_delay=delay_minutes,
            status=TrainStatus.DELAYED.value,
            captured_at=now,
        )
    db.commit()
    _ = result


def seed() -> None:
    db = SessionLocal()
    try:
        user = ensure_demo_user(db)
        stations = upsert_stations(db)
        trains = upsert_trains(db, stations)
        db.commit()
        clear_demo_state(db, user, trains)
        ensure_demo_profiles(db, user)

        scenarios = [
            ("A", "Safe connection", 0),
            ("B", "Caution", 45),
            ("C", "High risk", 75),
            ("D", "Missed connection", 95),
        ]
        start = today_ist()
        now = datetime.now(UTC)
        created: list[tuple[str, Journey]] = []
        for offset, (letter, label, delay) in enumerate(scenarios):
            travel_date = start + timedelta(days=offset)
            payload = JourneyCreate(
                name=f"Bengaluru → Vijayawada · Scenario {letter}",
                travel_date=travel_date,
                legs=[
                    JourneyLegCreate(
                        train_number="FM1001",
                        from_station_code="SBC",
                        to_station_code="MAS",
                    ),
                    JourneyLegCreate(
                        train_number="FM2001",
                        from_station_code="MAS",
                        to_station_code="BZA",
                    ),
                ],
                notes=f"Demo scenario {letter}: {label}. All data is simulated.",
            )
            journey, _ = create_journey(db, user, payload, now=now)
            apply_scenario_delay(db, user, journey, delay_minutes=delay, scenario=letter, now=now)
            created.append((letter, journey))
            print(
                f"Seeded scenario {letter} ({label}, {delay} min delay) "
                f"journey={journey.id} travel_date={travel_date}"
            )

        # A second, non-scenario journey to demonstrate a single-train trip and
        # a journey requiring no connection analysis.
        single = JourneyCreate(
            name="Chennai weekend trip",
            travel_date=start + timedelta(days=2),
            legs=[
                JourneyLegCreate(
                    train_number="FM2002",
                    from_station_code="MAS",
                    to_station_code="BZA",
                )
            ],
            notes="Single-leg demo journey. Simulated data.",
        )
        single_journey, _ = create_journey(db, user, single, now=now)
        print(f"Seeded single-leg journey={single_journey.id}")

        print(
            f"Seed complete: {len(STATIONS)} stations, {len(TRAINS)} trains, "
            f"{len(created) + 1} journeys. All data is simulated."
        )
    finally:
        db.close()


if __name__ == "__main__":
    seed()
