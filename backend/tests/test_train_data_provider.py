"""Train-data provider and timetable tests."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import delete

from app.core.config import settings
from app.models import Train, TrainStatusSnapshot
from app.services.train_data.service import TrainDataService

IST = ZoneInfo("Asia/Kolkata")
SERVICE_DATE = date(2026, 12, 20)


def test_timetable_uses_local_times_and_stops(db):
    service = TrainDataService(db)
    timetable = service.get_timetable("FM1001", SERVICE_DATE)
    assert timetable is not None
    assert timetable.train_number == "FM1001"
    assert len(timetable.stops) == 4
    mas = timetable.stop_for("MAS")
    assert mas is not None
    assert mas.scheduled_arrival == datetime(2026, 12, 20, 11, 30, tzinfo=IST)
    assert mas.platform == "8"


def test_unknown_train_returns_none(db):
    service = TrainDataService(db)
    assert service.get_timetable("ZZ9999", SERVICE_DATE) is None


def test_midnight_crossing_arrival_is_next_day(db):
    service = TrainDataService(db)
    timetable = service.get_timetable("FM2003", SERVICE_DATE)
    assert timetable is not None
    bza = timetable.stop_for("BZA")
    assert bza is not None
    assert bza.scheduled_arrival == datetime(2026, 12, 21, 2, 20, tzinfo=IST)
    assert bza.day_offset == 1


def test_search_services_returns_route_options(db):
    start = datetime(2026, 12, 20, 0, 0, tzinfo=IST)
    service = TrainDataService(db)
    timetables = service.search_alternatives_timetables(
        "MAS",
        "BZA",
        earliest_departure=start,
        latest_departure=start + timedelta(days=1),
        limit=20,
    )
    numbers = {timetable.train_number for timetable in timetables}
    assert {"FM2001", "FM2002", "FM2003", "FM2004", "FM2005"} <= numbers
    for timetable in timetables:
        departure = timetable.stop_for("MAS").scheduled_departure
        assert departure.date() == SERVICE_DATE


def test_platform_matrix_transfer_estimate(db):
    service = TrainDataService(db)
    estimate = service.get_transfer_estimate("MAS", "8", "3")
    assert estimate.minutes == 12
    assert estimate.source == "platform_matrix"
    assert estimate.platforms_known is True


def test_unknown_platform_uses_non_zero_station_default(db):
    service = TrainDataService(db)
    estimate = service.get_transfer_estimate("MAS", None, None)
    assert estimate.minutes == 12
    assert estimate.source == "station_default_unknown_platform"
    assert estimate.minutes != 0


def test_unknown_station_transfer_is_none(db):
    service = TrainDataService(db)
    estimate = service.get_transfer_estimate("NOPE", "1", "2")
    assert estimate.minutes is None
    assert estimate.source == "unknown_station"


def test_running_status_reads_latest_snapshot(db):
    train = db.query(Train).filter(Train.number == "FM1002").one()
    service_date = date(2027, 1, 1)
    snapshot = TrainStatusSnapshot(
        train_id=train.id,
        service_date=service_date,
        captured_at=datetime.now(UTC),
        delay_minutes=33,
        status="delayed",
        confidence=0.75,
        data_source="simulated",
        is_live=False,
        note="provider test",
    )
    db.add(snapshot)
    db.commit()
    try:
        service = TrainDataService(db)
        status = service.provider.get_running_status("FM1002", service_date)
        assert status is not None
        assert status.delay_minutes == 33
        assert status.status.value == "delayed"
        assert status.confidence == 0.75
        assert status.is_live is False
        assert status.data_source == "simulated"
    finally:
        db.execute(
            delete(TrainStatusSnapshot).where(
                TrainStatusSnapshot.train_id == train.id,
                TrainStatusSnapshot.service_date == service_date,
            )
        )
        db.commit()


def test_baseline_running_status_uses_configured_stale_window(db, monkeypatch):
    monkeypatch.setattr(settings, "risk_stale_data_seconds", 60)
    status = TrainDataService(db).provider.get_running_status("FM1002", date(2030, 1, 1))
    assert status is not None
    assert status.stale_after_seconds == 60


def test_provider_health_is_explicitly_simulated(db):
    health = TrainDataService(db).provider_health()
    assert health.is_live is False
    assert health.data_source == "simulated"
    assert "simulated" in (health.notes or "").lower()
    assert health.details["trains"] >= 1
