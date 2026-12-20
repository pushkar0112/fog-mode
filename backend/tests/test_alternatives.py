"""Alternative recommendation engine tests."""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy import select

from app.models import Journey, User
from app.services.alternatives.engine import find_alternatives
from app.services.monitor import latest_analyses, refresh_journey
from app.services.train_data.service import TrainDataService

IST = ZoneInfo("Asia/Kolkata")


def _scenario_c(db):
    user = db.scalar(select(User))
    journey = db.scalar(
        select(Journey).where(Journey.user_id == user.id, Journey.name.ilike("%Scenario C%"))
    )
    assert journey is not None
    refresh_journey(db, journey, user=user, commit=True)
    analysis = latest_analyses(db, journey.id)[0]
    return user, journey, analysis


def test_high_risk_connection_has_same_day_feasible_alternatives(db):
    user, journey, analysis = _scenario_c(db)
    assert analysis.risk_level == "high_risk"
    assert analysis.alternatives, "expected simulated alternatives for scenario C"
    alternatives = sorted(analysis.alternatives, key=lambda item: item.rank)
    assert alternatives[0].rank == 1
    assert all(alternative.feasibility in {"feasible", "marginal"} for alternative in alternatives)
    assert all(alternative.transfer_buffer_minutes >= 0 for alternative in alternatives)
    assert all(alternative.data_source == "simulated" for alternative in alternatives)
    assert all(alternative.train.number != "FM2001" for alternative in alternatives)
    departures = [alternative.estimated_departure for alternative in alternatives]
    assert departures == sorted(departures), "alternatives must be ranked by earliest departure"
    # Same-day alternatives should outrank next-day duplicates.
    assert alternatives[0].service_date == journey.legs[0].service_date
    assert alternatives[0].reason


def test_no_services_produces_honest_message(monkeypatch, db):
    user, journey, analysis = _scenario_c(db)
    data_service = TrainDataService(db)
    from app.services.alternatives import engine as alternatives_engine

    monkeypatch.setattr(
        alternatives_engine.TrainDataService,
        "search_alternatives_timetables",
        lambda self, *args, **kwargs: [],
    )
    from_runtime = data_service.status_for_leg(journey.legs[0])
    result = alternatives_engine.find_alternatives(
        db,
        data_service,
        journey.legs[0],
        journey.legs[1],
        from_runtime,
        user,
    )
    assert result.candidates == []
    assert "no alternative is invented" in result.message.lower()


def test_late_arrival_with_no_remaining_service_returns_no_alternatives(db):
    user, journey, _ = _scenario_c(db)
    data_service = TrainDataService(db)
    from_runtime = data_service.status_for_leg(journey.legs[0])
    travel_day = from_runtime.scheduled_arrival.date()
    from_runtime.estimated_arrival = datetime(
        travel_day.year, travel_day.month, travel_day.day, 22, 55, tzinfo=IST
    )
    result = find_alternatives(
        db,
        data_service,
        journey.legs[0],
        journey.legs[1],
        from_runtime,
        user,
        search_horizon_hours=2,
    )
    assert result.candidates == []
    assert "no" in result.message.lower()


def test_alternatives_are_not_invented_when_arrival_unknown(db):
    user, journey, _ = _scenario_c(db)
    data_service = TrainDataService(db)
    from_runtime = data_service.status_for_leg(journey.legs[0])
    from_runtime.estimated_arrival = None
    result = find_alternatives(
        db, data_service, journey.legs[0], journey.legs[1], from_runtime, user
    )
    assert result.candidates == []
    assert "estimated arrival" in result.message.lower()


def test_stale_delay_cannot_rescue_an_unreachable_train(db, monkeypatch):
    from dataclasses import replace
    from datetime import timedelta

    from app.core.constants import TrainStatus

    user, journey, _ = _scenario_c(db)
    service = TrainDataService(db)
    incoming, onward = journey.legs
    runtime = service.status_for_leg(incoming)
    # FM2005 leaves at 14:15. Five minutes is insufficient unless delayed.
    runtime.estimated_arrival = runtime.estimated_arrival.replace(hour=14, minute=10)
    original = service.provider.get_running_status

    def delayed(number, day, *, now):
        return replace(
            original(number, day, now=now),
            status=TrainStatus.DELAYED,
            delay_minutes=60,
            stop_delays={},
            captured_at=now - timedelta(hours=1),
        )

    monkeypatch.setattr(service.provider, "get_running_status", delayed)
    result = find_alternatives(db, service, incoming, onward, runtime, user)
    assert result.candidates
    for item in result.candidates:
        assert item.timetable.train_number != "FM2005"
        assert item.estimated_departure == item.scheduled_departure
        assert item.estimated_arrival == item.scheduled_arrival
        assert "stale" in item.reason and not item.is_live


def test_missing_onward_status_and_cancellation_without_delay(db, monkeypatch):
    from dataclasses import replace

    from app.core.constants import RiskLevel, TrainStatus
    from app.services.risk_engine.engine import evaluate_connection

    user, journey, _ = _scenario_c(db)
    service = TrainDataService(db)
    incoming, onward = journey.legs
    first = service.status_for_leg(incoming)
    first.estimated_arrival = first.scheduled_arrival
    status = service.status_for_leg(onward).status
    for update, expected in [
        (None, RiskLevel.UNKNOWN),
        (replace(status, status=TrainStatus.UNKNOWN, delay_minutes=None), RiskLevel.UNKNOWN),
        (replace(status, status=TrainStatus.CANCELLED, delay_minutes=None), RiskLevel.MISSED),
    ]:
        monkeypatch.setattr(
            service.provider, "get_running_status", lambda *a, value=update, **kw: value
        )
        second = service.status_for_leg(onward)
        context, _ = service.build_connection_context(
            journey, incoming, onward, first, second, user
        )
        assert evaluate_connection(context).risk_level == expected
