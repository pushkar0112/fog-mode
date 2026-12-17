"""Phase 8 regression tests: Train API contract, live intelligence, planner and alternatives."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import httpx
import pytest
from pydantic import ValidationError
from sqlalchemy import delete, select

from app.core.constants import DataSource, TrainStatus
from app.models import Journey, Notification, Station, Train, User
from app.schemas.journey import JourneyLegCreate
from app.schemas.train import TrainOut
from app.services.alternatives.engine import find_alternatives
from app.services.journeys import build_legs
from app.services.notifications.service import NotificationService
from app.services.train_data.mock import MockTrainDataProvider
from app.services.train_data.quota import RailRadarQuotaManager
from app.services.train_data.railradar import RailRadarProvider
from app.services.train_data.railradar_client import RailRadarClient
from app.services.train_data.service import (
    TrainDataService,
    ensure_timetable_train,
    today_in_timezone,
)
from app.services.train_data.types import (
    RunningStatus,
    StationInfo,
    Timetable,
    TimetableStop,
    TransferEstimate,
)

IST = ZoneInfo("Asia/Kolkata")


def _journeys(api):
    response = api.get("/api/v1/journeys")
    assert response.status_code == 200
    return response.json()["items"]


def _scenario(api, letter: str) -> dict:
    return next(item for item in _journeys(api) if f"Scenario {letter}" in item["name"])


def _live_payload(*, updated_at: datetime | None, delay: int | None, status: str = "RUNNING"):
    data: dict = {
        "trainNumber": "12919",
        "status": status,
        "lastHalt": {"code": "INDB", "name": "Indore Junction"},
        "nextHalt": {
            "stationCode": "UJN",
            "stationName": "Ujjain Junction",
            "platform": "3",
        },
        "exceptions": [],
        "route": [],
    }
    if delay is not None:
        data["runningDelayMinutes"] = delay
    if updated_at is not None:
        data["currentLocation"] = {
            "code": "INDB",
            "stationName": "Indore Junction",
            "updatedAt": updated_at.isoformat(),
        }
    return {
        "success": True,
        "data": data,
        "meta": {
            "traceId": "trace-phase8",
            # Response time must not be mistaken for source telemetry time.
            "timestamp": datetime(2026, 12, 17, 12, 0, tzinfo=IST).isoformat(),
        },
    }


def _provider_for_payload(db, payload: dict):
    quota = RailRadarQuotaManager()
    client = RailRadarClient(
        api_key="rr_test_key",
        quota_manager=quota,
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json=payload)),
    )
    return RailRadarProvider(db, client=client, quota_manager=quota)


# 1. Known Train API bug and response contract ------------------------------


def test_train_list_returns_schema_valid_page_with_pagination_and_filters(api):
    response = api.get("/api/v1/trains")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total"] >= 10
    assert len(body["items"]) == 10 or len(body["items"]) == min(50, body["total"])
    for item in body["items"]:
        assert "created_at" in item
        TrainOut.model_validate(item)

    first_page = api.get("/api/v1/trains", params={"limit": 3, "offset": 0}).json()
    second_page = api.get("/api/v1/trains", params={"limit": 3, "offset": 3}).json()
    assert first_page["total"] == second_page["total"] == body["total"]
    assert len(first_page["items"]) == 3
    assert len(second_page["items"]) == 3
    assert {item["id"] for item in first_page["items"]}.isdisjoint(
        {item["id"] for item in second_page["items"]}
    )
    beyond = api.get(
        "/api/v1/trains", params={"limit": 3, "offset": body["total"] + 10}
    ).json()
    assert beyond["items"] == []
    assert beyond["total"] == body["total"]

    filtered = api.get("/api/v1/trains", params={"q": "FM1001"})
    assert filtered.status_code == 200, filtered.text
    filtered_body = filtered.json()
    assert filtered_body["total"] == 1
    assert [item["number"] for item in filtered_body["items"]] == ["FM1001"]
    TrainOut.model_validate(filtered_body["items"][0])

    missing = api.get("/api/v1/trains", params={"q": "NO-SUCH-TRAIN"})
    assert missing.status_code == 200
    assert missing.json() == {"items": [], "total": 0}

    injection = api.get("/api/v1/trains", params={"q": "'; DROP TABLE trains;--"})
    assert injection.status_code == 200
    assert injection.json()["items"] == []
    assert api.get("/api/v1/trains", params={"offset": -1}).status_code == 422
    assert api.get("/api/v1/trains", params={"limit": 0}).status_code == 422

    # Missing required response data is rejected by the declared schema rather
    # than silently defaulted.
    with pytest.raises(ValidationError):
        TrainOut.model_validate({})


# 2. RailRadar running-status normalization ---------------------------------


def test_live_normalization_uses_current_location_code_and_distinct_timestamps(db):
    fetched = datetime(2026, 12, 17, 12, 0, tzinfo=IST)
    updated = fetched - timedelta(minutes=2)
    payload = _live_payload(updated_at=updated, delay=25, status="DELAYED")
    payload["data"]["currentLocation"] = {
        "code": "INDB",
        "stationName": "Indore Junction",
        "updatedAt": updated.isoformat(),
    }
    payload["data"]["nextHalt"]["expectedArrival"] = "2026-12-18T01:20:00+05:30"
    provider = _provider_for_payload(db, payload)

    status = provider.get_running_status("12919", date(2026, 12, 17), now=fetched)
    assert status is not None
    assert status.current_station_code == "INDB"
    assert status.current_station_name == "Indore Junction"
    assert status.next_station_code == "UJN"
    assert status.next_station_name == "Ujjain Junction"
    assert status.platform == "3"
    assert status.expected_arrival == datetime(2026, 12, 18, 1, 20, tzinfo=IST)
    assert status.source_updated_at == updated
    assert status.fetched_at == fetched
    assert status.source_updated_at != status.fetched_at
    assert status.delay_minutes == 25
    assert status.status is TrainStatus.DELAYED
    assert status.is_stale(fetched) is False


def test_live_missing_delay_or_source_time_becomes_unknown_not_on_time(db):
    fetched = datetime(2026, 12, 17, 12, 0, tzinfo=IST)
    provider = _provider_for_payload(
        db, _live_payload(updated_at=None, delay=None, status="RUNNING")
    )
    status = provider.get_running_status("12919", date(2026, 12, 17), now=fetched)
    assert status is not None
    assert status.status is TrainStatus.UNKNOWN
    assert status.delay_minutes is None
    assert status.source_updated_at is None
    assert status.fetched_at == fetched
    assert status.is_stale(fetched) is True
    assert status.platform == "3"  # Provider-supplied, not fabricated.

    # Missing delay with a source timestamp is also UNKNOWN, not zero delay.
    fresh = fetched - timedelta(minutes=1)
    provider2 = _provider_for_payload(
        db, _live_payload(updated_at=fresh, delay=None, status="RUNNING")
    )
    status2 = provider2.get_running_status("12919", date(2026, 12, 17), now=fetched)
    assert status2 is not None
    assert status2.status is TrainStatus.UNKNOWN
    assert status2.delay_minutes is None
    assert status2.source_updated_at == fresh


# 3. API status exposure and UNKNOWN handling -------------------------------


def test_status_endpoint_exposes_provider_fields_without_fabricating_missing_values(
    api, monkeypatch
):
    detail = api.get("/api/v1/trains/FM1001").json()
    codes = [stop["station"]["code"] for stop in detail["stops"]]
    request_time = datetime.now(UTC)
    captured = request_time - timedelta(seconds=30)
    expected = request_time + timedelta(minutes=40)

    def fake_status(self, train_number, service_date, *, now=None):
        return RunningStatus(
            train_number=train_number,
            service_date=service_date,
            status=TrainStatus.UNKNOWN,
            delay_minutes=None,
            captured_at=captured,
            confidence=0.25,
            data_source="railradar",
            is_live=True,
            stale_after_seconds=900,
            current_station_code=codes[0],
            current_station_name="Provider current name",
            next_station_code=codes[1],
            next_station_name="Provider next name",
            note="Live response had no delay.",
            fetched_at=request_time,
            source_updated_at=captured,
            expected_arrival=expected,
            platform="7",
        )

    monkeypatch.setattr(MockTrainDataProvider, "get_running_status", fake_status)
    response = api.get("/api/v1/trains/FM1001/status")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "unknown"
    assert body["delay_minutes"] is None
    assert body["is_live"] is True
    assert body["current_station_code"] == codes[0]
    assert body["next_station_code"] == codes[1]
    assert body["next_station_name"] == detail["stops"][1]["station"]["name"]
    assert body["expected_arrival"] is not None
    assert body["platform"] == "7"
    assert body["fetched_at"] is not None
    assert body["source_updated_at"] != body["fetched_at"]
    assert all(stop["estimated_arrival"] is None for stop in body["stops"])
    assert all(stop["estimated_departure"] is None for stop in body["stops"])
    assert all(stop["delay_minutes"] is None for stop in body["stops"])


def _fake_running_status(train_number: str, service_date: date, status: TrainStatus):
    now = datetime.now(UTC)
    return RunningStatus(
        train_number=train_number,
        service_date=service_date,
        status=status,
        delay_minutes=None,
        captured_at=now,
        confidence=0.25 if status is TrainStatus.UNKNOWN else 0.9,
        data_source="simulated",
        is_live=False,
        stale_after_seconds=900,
        fetched_at=now,
    )


def test_single_leg_unknown_is_never_reported_as_safe(api, monkeypatch):
    monkeypatch.setattr(
        MockTrainDataProvider,
        "get_running_status",
        lambda self, train_number, service_date, *, now=None: _fake_running_status(
            train_number, service_date, TrainStatus.UNKNOWN
        ),
    )
    payload = {
        "name": "Phase 8 unknown single leg",
        "travel_date": (today_in_timezone() + timedelta(days=25)).isoformat(),
        "legs": [
            {
                "train_number": "FM1001",
                "from_station_code": "SBC",
                "to_station_code": "MAS",
            }
        ],
    }
    created = api.post("/api/v1/journeys", json=payload)
    assert created.status_code == 201, created.text
    journey = created.json()["journey"]
    try:
        assert journey["worst_risk"] == "unknown"
        assert journey["worst_risk_label"] == "Unverified"
        assert journey["delay_minutes"] is None
        assert journey["legs"][0]["status"] == "unknown"
        assert journey["legs"][0]["is_stale"] is False
        assert journey["connections"] == []

        risk = api.get(f"/api/v1/journeys/{journey['id']}/risk")
        assert risk.status_code == 200, risk.text
        risk_body = risk.json()
        assert risk_body["worst_risk"] == "unknown"
        assert risk_body["worst_risk_score"] == 50
        assert risk_body["data_source"] == "simulated"
        assert risk_body["simulated"] is True
        assert "unverified" in risk_body["overall_recommendation"].lower()
    finally:
        api.delete(f"/api/v1/journeys/{journey['id']}")


def test_single_leg_cancelled_is_not_reported_as_on_time(api, monkeypatch):
    monkeypatch.setattr(
        MockTrainDataProvider,
        "get_running_status",
        lambda self, train_number, service_date, *, now=None: _fake_running_status(
            train_number, service_date, TrainStatus.CANCELLED
        ),
    )
    payload = {
        "name": "Phase 8 cancelled single leg",
        "travel_date": (today_in_timezone() + timedelta(days=25)).isoformat(),
        "legs": [
            {
                "train_number": "FM1001",
                "from_station_code": "SBC",
                "to_station_code": "MAS",
            }
        ],
    }
    created = api.post("/api/v1/journeys", json=payload)
    assert created.status_code == 201, created.text
    journey = created.json()["journey"]
    try:
        assert journey["legs"][0]["status"] == "cancelled"
        assert journey["legs"][0]["delay_minutes"] is None
        assert journey["worst_risk"] == "unknown"
        assert journey["delay_minutes"] is None
    finally:
        api.delete(f"/api/v1/journeys/{journey['id']}")


# 4. Journey planning and live-provider train persistence -------------------


def test_build_legs_resolves_live_provider_train_not_in_local_catalogue(db):
    travel_date = today_in_timezone() + timedelta(days=6)
    source = db.scalar(select(Station).where(Station.code == "SBC"))
    dest = db.scalar(select(Station).where(Station.code == "MAS"))
    assert source is not None and dest is not None
    train_number = "RR9999"
    departure = datetime(
        travel_date.year, travel_date.month, travel_date.day, 8, 0, tzinfo=IST
    )
    arrival = departure + timedelta(hours=5)

    def station_info(st):
        return StationInfo(
            id=st.id,
            code=st.code,
            name=st.name,
            city=st.city,
            state=st.state,
            timezone=st.timezone,
        )

    timetable = Timetable(
        train_id=uuid.uuid4(),
        train_number=train_number,
        train_name="Provider Express",
        operator="RailRadar",
        service_date=travel_date,
        source_code="SBC",
        destination_code="MAS",
        stops=(
            TimetableStop(
                station=station_info(source),
                sequence=1,
                scheduled_arrival=None,
                scheduled_departure=departure,
                platform="1",
                day_offset=0,
                distance_km=0,
            ),
            TimetableStop(
                station=station_info(dest),
                sequence=2,
                scheduled_arrival=arrival,
                scheduled_departure=None,
                platform="2",
                day_offset=0,
                distance_km=350,
            ),
        ),
        data_source=DataSource.RAILRADAR.value,
        is_live=True,
    )

    class StubService:
        def get_timetable(self, number, service_date):
            if number.upper() == train_number and service_date == travel_date:
                return timetable
            return None

    specs = [
        JourneyLegCreate(
            train_number=train_number,
            from_station_code="SBC",
            to_station_code="MAS",
        )
    ]
    try:
        legs = build_legs(db, StubService(), specs, travel_date)
        assert len(legs) == 1
        assert legs[0].scheduled_departure == departure
        assert legs[0].scheduled_arrival == arrival
        train = db.scalar(select(Train).where(Train.number == train_number))
        assert train is not None
        assert train.id == legs[0].train_id
        assert train.source_station_id == source.id
        assert train.destination_station_id == dest.id
        assert train.data_source == DataSource.RAILRADAR.value
    finally:
        db.rollback()


def test_ensure_timetable_train_is_idempotent_and_does_not_invent_fields(db):
    code_a, code_b = "ZQA", "ZQB"
    info_a = StationInfo(
        id=uuid.uuid4(),
        code=code_a,
        name="Provider Origin",
        city="Provider City",
        state="",
        timezone="Asia/Kolkata",
    )
    info_b = StationInfo(
        id=uuid.uuid4(),
        code=code_b,
        name="Provider Destination",
        city="Provider City Two",
        state="",
        timezone="Asia/Kolkata",
    )
    departure = datetime(2027, 1, 10, 9, 0, tzinfo=IST)
    timetable = Timetable(
        train_id=uuid.uuid4(),
        train_number="RR8888",
        train_name="Provider Train",
        operator="RailRadar",
        service_date=date(2027, 1, 10),
        source_code=code_a,
        destination_code=code_b,
        stops=(
            TimetableStop(
                station=info_a,
                sequence=1,
                scheduled_arrival=None,
                scheduled_departure=departure,
                platform=None,
                day_offset=0,
                distance_km=None,
            ),
            TimetableStop(
                station=info_b,
                sequence=2,
                scheduled_arrival=departure + timedelta(hours=2),
                scheduled_departure=None,
                platform=None,
                day_offset=0,
                distance_km=None,
            ),
        ),
        data_source=DataSource.RAILRADAR.value,
        is_live=True,
    )
    try:
        first = ensure_timetable_train(db, timetable)
        second = ensure_timetable_train(db, timetable)
        assert first.id == second.id == timetable.train_id
        assert first.number == "RR8888"
        assert first.is_demo is False
        assert first.data_source == DataSource.RAILRADAR.value
        station_a = db.scalar(select(Station).where(Station.code == code_a))
        station_b = db.scalar(select(Station).where(Station.code == code_b))
        assert station_a is not None and station_b is not None
        assert station_a.is_demo is False
        assert station_a.name == "Provider Origin"
        assert station_a.city == "Provider City"
        assert station_a.state == ""
    finally:
        db.rollback()


# 5. Alternatives: live source metadata, validation and explanation ---------


def _live_alternative_timetable(
    *,
    train_number: str,
    departure: datetime,
    arrival: datetime,
    is_live: bool = True,
):
    def station(code, name):
        return StationInfo(
            id=uuid.uuid5(uuid.NAMESPACE_DNS, f"test.station.{code}"),
            code=code,
            name=name,
            city=name,
            state="",
            timezone="Asia/Kolkata",
        )

    mas = station("MAS", "MGR Chennai Central")
    bza = station("BZA", "Vijayawada Junction")
    return Timetable(
        train_id=uuid.uuid5(uuid.NAMESPACE_DNS, f"test.train.{train_number}"),
        train_number=train_number,
        train_name="Live Test Express",
        operator="RailRadar",
        service_date=departure.astimezone(IST).date(),
        source_code="MAS",
        destination_code="BZA",
        stops=(
            TimetableStop(
                station=mas,
                sequence=1,
                scheduled_arrival=None,
                scheduled_departure=departure,
                platform="4",
                day_offset=0,
                distance_km=0,
            ),
            TimetableStop(
                station=bza,
                sequence=2,
                scheduled_arrival=arrival,
                scheduled_departure=None,
                platform="5",
                day_offset=0,
                distance_km=430,
            ),
        ),
        data_source=DataSource.RAILRADAR.value if is_live else DataSource.SIMULATED.value,
        is_live=is_live,
    )


def _alternative_stub_service(timetables):
    class StubProvider:
        def get_running_status(self, *args, **kwargs):
            return None

    class StubService:
        provider = StubProvider()

        def search_alternatives_timetables(self, *args, **kwargs):
            return timetables

        def get_transfer_estimate(self, station_code, from_platform, to_platform):
            return TransferEstimate(
                minutes=10.0,
                source="platform_matrix",
                from_platform=from_platform,
                to_platform=to_platform,
                platforms_known=True,
            )

    return StubService()


def test_alternatives_use_live_timetable_source_when_status_is_absent(db):
    user = db.scalar(select(User))
    journey = db.scalar(
        select(Journey).where(Journey.user_id == user.id, Journey.name.ilike("%Scenario C%"))
    )
    assert user is not None and journey is not None
    from_leg, to_leg = sorted(journey.legs, key=lambda leg: leg.sequence)
    runtime = TrainDataService(db).status_for_leg(from_leg)
    runtime.estimated_arrival = from_leg.scheduled_arrival + timedelta(minutes=45)
    departure = runtime.estimated_arrival + timedelta(hours=2)
    arrival = departure + timedelta(hours=4)
    timetable = _live_alternative_timetable(
        train_number="RR7777", departure=departure, arrival=arrival
    )
    result = find_alternatives(
        db,
        _alternative_stub_service([timetable]),
        from_leg,
        to_leg,
        runtime,
        user,
    )
    assert len(result.candidates) == 1
    candidate = result.candidates[0]
    assert candidate.data_source == DataSource.RAILRADAR.value
    assert candidate.is_live is True
    assert "Better than booked" in candidate.reason
    assert "no running status was supplied" in candidate.reason
    assert "simulated" not in result.message.lower()


def test_alternatives_reject_invalid_arrival_before_departure(db):
    user = db.scalar(select(User))
    journey = db.scalar(
        select(Journey).where(Journey.user_id == user.id, Journey.name.ilike("%Scenario C%"))
    )
    assert user is not None and journey is not None
    from_leg, to_leg = sorted(journey.legs, key=lambda leg: leg.sequence)
    runtime = TrainDataService(db).status_for_leg(from_leg)
    runtime.estimated_arrival = from_leg.scheduled_arrival + timedelta(minutes=45)
    departure = runtime.estimated_arrival + timedelta(hours=2)
    invalid = _live_alternative_timetable(
        train_number="RR7778",
        departure=departure,
        arrival=departure - timedelta(minutes=5),
    )
    result = find_alternatives(
        db,
        _alternative_stub_service([invalid]),
        from_leg,
        to_leg,
        runtime,
        user,
    )
    assert result.candidates == []
    assert "No alternative is recommended" in result.message


# 6. Notification deduplication across observations and analyses -------------


def test_alternative_alert_dedupe_key_is_stable_across_analyses():
    recorded: list[str] = []

    class RecordingService(NotificationService):
        def __init__(self):
            self.email = None
            self.sms = None

        def create(self, **kwargs):
            recorded.append(kwargs["dedupe_key"])
            return None

    journey = SimpleNamespace(id=uuid.uuid4(), monitoring_state="active")
    user = SimpleNamespace(
        risk_alerts=True,
        alternative_alerts=True,
        stale_data_alerts=False,
    )
    from_leg = SimpleNamespace(
        id=uuid.uuid4(),
        train=SimpleNamespace(number="FM1001"),
        to_station=SimpleNamespace(code="MAS", name="Chennai Central"),
    )
    to_leg = SimpleNamespace(
        id=uuid.uuid4(),
        train=SimpleNamespace(number="FM2001"),
        to_station=SimpleNamespace(code="BZA", name="Vijayawada"),
    )
    feasible = SimpleNamespace(
        timetable=SimpleNamespace(
            train_number="FM2005",
            train_name="Delta Express",
            service_date=date(2027, 1, 10),
        ),
        estimated_departure=datetime(2027, 1, 10, 14, 15, tzinfo=IST),
        scheduled_departure=datetime(2027, 1, 10, 14, 15, tzinfo=IST),
        transfer_buffer_minutes=42.0,
        is_live=False,
    )

    def analysis(identifier):
        return SimpleNamespace(
            id=identifier,
            from_leg=from_leg,
            to_leg=to_leg,
            from_leg_id=from_leg.id,
            to_leg_id=to_leg.id,
            risk_level="high_risk",
            risk_score=80,
            connection_buffer_minutes=-10.0,
            recommended_action="Find an alternative.",
            inputs={"is_live": False},
            is_data_stale=False,
        )

    service = RecordingService()
    first_analysis = analysis(uuid.uuid4())
    second_analysis = analysis(uuid.uuid4())
    service.notify_risk_changes(
        user, journey, {}, [first_analysis], {first_analysis.id: [feasible]}
    )
    service.notify_risk_changes(
        user, journey, {}, [second_analysis], {second_analysis.id: [feasible]}
    )
    alt_keys = [key for key in recorded if key.startswith("alternative:")]
    assert len(alt_keys) == 2
    assert alt_keys[0] == alt_keys[1]
    assert "FM2005" in alt_keys[0]
    assert "2027-01-10" in alt_keys[0]


def test_delay_notification_re_escalation_after_recovery_creates_new_alert(db):
    user = db.scalar(select(User))
    journey = db.scalar(
        select(Journey).where(Journey.user_id == user.id, Journey.name.ilike("%Scenario C%"))
    )
    leg = sorted(journey.legs, key=lambda item: item.sequence)[0]
    first_captured = datetime(2027, 1, 10, 8, 0, tzinfo=UTC)
    later_captured = datetime(2027, 1, 10, 8, 30, tzinfo=UTC)
    keys = [
        f"delay:{journey.id}:{leg.train.number}:{leg.service_date.isoformat()}:88:delayed:{stamp.isoformat()}"
        for stamp in (first_captured, later_captured)
    ]
    db.execute(delete(Notification).where(Notification.dedupe_key.in_(keys)))
    db.commit()
    service = NotificationService(db)
    try:
        first = service.notify_delay_increase(
            user,
            journey,
            leg,
            old_delay=20,
            new_delay=88,
            status="delayed",
            captured_at=first_captured,
        )
        duplicate_same_observation = service.notify_delay_increase(
            user,
            journey,
            leg,
            old_delay=20,
            new_delay=88,
            status="delayed",
            captured_at=first_captured,
        )
        re_escalated = service.notify_delay_increase(
            user,
            journey,
            leg,
            old_delay=10,
            new_delay=88,
            status="delayed",
            captured_at=later_captured,
        )
        assert first is not None
        assert duplicate_same_observation is None
        assert re_escalated is not None
        assert re_escalated.dedupe_key != first.dedupe_key
    finally:
        db.execute(delete(Notification).where(Notification.dedupe_key.in_(keys)))
        db.commit()
