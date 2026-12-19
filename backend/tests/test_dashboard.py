"""Regression tests for dashboard next-departure selection."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from app.api.v1.dashboard import pick_next_departure
from app.services.train_data.service import today_in_timezone

IST = ZoneInfo("Asia/Kolkata")


def _leg(*, departure, train_number="FM1001"):
    return SimpleNamespace(
        sequence=0,
        scheduled_departure=departure,
        scheduled_arrival=departure + timedelta(hours=4),
        train=SimpleNamespace(number=train_number, name=f"Train {train_number}"),
        from_station=SimpleNamespace(code="SBC", name="KSR Bengaluru"),
    )


def _journey(journey_id, name, legs):
    return SimpleNamespace(id=journey_id, name=name, legs=legs)


def test_past_same_day_departure_is_never_selected():
    now = datetime(2026, 12, 16, 12, 30, tzinfo=IST)
    past = _journey(
        "past",
        "Already departed",
        [
            _leg(departure=datetime(2026, 12, 16, 6, 0, tzinfo=IST)),
            _leg(departure=datetime(2026, 12, 16, 12, 0, tzinfo=IST), train_number="FM2001"),
        ],
    )
    future = _journey(
        "future",
        "Tomorrow",
        [_leg(departure=datetime(2026, 12, 17, 6, 0, tzinfo=IST), train_number="FM1002")],
    )

    selected = pick_next_departure([past, future], now)

    assert selected is not None
    assert selected["journey_id"] == "future"
    assert selected["departure"] > now


def test_only_past_departures_returns_none():
    now = datetime(2026, 12, 16, 12, 30, tzinfo=IST)
    past = _journey(
        "past",
        "Already departed",
        [_leg(departure=datetime(2026, 12, 16, 6, 0, tzinfo=IST))],
    )

    assert pick_next_departure([past], now) is None


def test_midnight_crossing_departure_is_compared_as_an_instant():
    now = datetime(2026, 12, 16, 23, 45, tzinfo=IST)
    late = _journey(
        "late",
        "Late tonight",
        [_leg(departure=datetime(2026, 12, 16, 23, 30, tzinfo=IST))],
    )
    overnight = _journey(
        "overnight",
        "Early tomorrow",
        [
            _leg(
                departure=datetime(2026, 12, 17, 0, 15, tzinfo=IST),
                train_number="FM2003",
            )
        ],
    )

    selected = pick_next_departure([late, overnight], now)

    assert selected is not None
    assert selected["journey_id"] == "overnight"
    assert selected["departure"].date().isoformat() == "2026-12-17"


def test_today_in_timezone_uses_ist_at_utc_date_boundary():
    # 20:00 UTC on 16 Dec is 01:30 IST on 17 Dec.
    instant = datetime(2026, 12, 16, 20, 0, tzinfo=UTC)
    assert today_in_timezone("Asia/Kolkata", now=instant).isoformat() == "2026-12-17"
