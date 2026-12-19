"""M5 Smart Boarding tests: booking validation, layout, confirmation, isolation."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from app.db.session import SessionLocal
from app.main import app
from app.models import Journey, JourneyLeg, TransferProfile
from app.services.journeys import ensure_demo_user
from app.services.monitor import refresh_journey

DAY = 60


@pytest.fixture(autouse=True)
def clean_boarding_state():
    yield
    with SessionLocal() as session:
        had_profiles = bool(session.scalars(select(TransferProfile)).all())
        session.execute(update(Journey).values(transfer_profile_id=None))
        session.commit()
        if had_profiles:
            user = ensure_demo_user(session)
            journeys = session.scalars(select(Journey).where(Journey.user_id == user.id)).all()
            for journey in journeys:
                if len(journey.legs) > 1:
                    refresh_journey(session, journey, user=user, notify=False, commit=True)


def _create_journey(api, *, name: str) -> dict:
    payload = {
        "name": name,
        "travel_date": (date.today() + timedelta(days=DAY)).isoformat(),
        "legs": [
            {"train_number": "FM1001", "from_station_code": "SBC", "to_station_code": "MAS"},
            {"train_number": "FM2001", "from_station_code": "MAS", "to_station_code": "BZA"},
        ],
    }
    response = api.post("/api/v1/journeys", json=payload)
    assert response.status_code == 201, response.text
    return response.json()["journey"]


def _other_user(email: str) -> dict:
    with TestClient(app) as other_client:
        reg = other_client.post(
            "/api/v1/auth/register",
            json={"email": email, "full_name": "Other Boarding User", "password": "StrongPass123!"},
        )
        assert reg.status_code == 201, reg.text
        return {"Authorization": f"Bearer {reg.json()['access_token']}"}


def test_boarding_layout_and_formation_are_data_driven_and_labelled_illustrative(api):
    journey = _create_journey(api, name="M5 layout journey")
    journey_id = journey["id"]
    try:
        overview = api.get(f"/api/v1/journeys/{journey_id}/boarding")
        assert overview.status_code == 200, overview.text
        body = overview.json()
        assert "illustrative" in body["data_note"].lower()
        assert len(body["legs"]) == 2
        leg = body["legs"][0]
        assert leg["status"] == "not_set"
        assert leg["booking"] is None
        assert leg["layout"] is None
        assert leg["supported_coaches"] == ["B1", "B2", "B3", "B4"]
        assert leg["formation"]["is_illustrative"] is True
        vehicles = leg["formation"]["vehicles"]
        assert vehicles[0]["kind"] == "locomotive"
        coaches = [item for item in vehicles if item["kind"] == "coach"]
        assert len(coaches) == 9
        assert {item["label"] for item in coaches if item["supported"]} == {
            "B1", "B2", "B3", "B4",
        }
        assert "platform" in leg["data_note"].lower()

        # Select a valid AC 3 Tier booking to receive the full berth map.
        saved = api.put(
            f"/api/v1/journeys/{journey_id}/legs/{leg['leg_id']}/booking",
            json={"travel_class": "3A", "coach": "B2", "berth_number": 20},
        )
        assert saved.status_code == 200, saved.text
        leg_after = saved.json()["legs"][0]
        assert leg_after["status"] == "selected"
        assert leg_after["booking"]["coach"] == "B2"
        assert leg_after["booking"]["berth_number"] == 20
        layout = leg_after["layout"]
        assert layout["scheme"] == "ac_3_tier_lhb_64"
        assert layout["is_illustrative"] is True
        assert layout["berth_count"] == 64
        assert len(layout["berths"]) == 64
        berth = next(item for item in layout["berths"] if item["number"] == 20)
        assert berth["bay"] == 3
        assert berth["kind"] == "bay"
        assert berth["level"] in {"lower", "middle", "upper"}
        assert berth["position"]["x"] <= 6.5
        assert layout["door"]["x"] < berth["position"]["x"]
        assert set(layout["berths"][0]) >= {"number", "kind", "bay", "side", "level", "position"}
        # Stored on the journey leg serializer as well.
        detail = api.get(f"/api/v1/journeys/{journey_id}").json()
        assert detail["legs"][0]["booking_class"] == "3A"
        assert detail["legs"][0]["booking_coach"] == "B2"
        assert detail["legs"][0]["booking_seat"] == 20
    finally:
        api.delete(f"/api/v1/journeys/{journey_id}")


def test_booking_validation_rejects_unsupported_class_coach_and_berth(api):
    journey = _create_journey(api, name="M5 validation journey")
    journey_id = journey["id"]
    leg_id = journey["legs"][0]["id"]
    try:
        for payload, code in [
            ({"travel_class": "2A", "coach": "A1", "berth_number": 1}, "unsupported_travel_class"),
            ({"travel_class": "SL", "coach": "S1", "berth_number": 1}, "unsupported_travel_class"),
            ({"travel_class": "3A", "coach": "S1", "berth_number": 1}, "unsupported_coach"),
            ({"travel_class": "3A", "coach": "B9", "berth_number": 1}, "unsupported_coach"),
            ({"travel_class": "3A", "coach": "B1", "berth_number": 0}, "validation_error"),
            ({"travel_class": "3A", "coach": "B1", "berth_number": 65}, "validation_error"),
        ]:
            response = api.put(
                f"/api/v1/journeys/{journey_id}/legs/{leg_id}/booking", json=payload
            )
            assert response.status_code == 422, (payload, response.text)
            assert response.json()["error"]["code"] == code
        # Nothing was persisted after rejected requests.
        assert api.get(f"/api/v1/journeys/{journey_id}/boarding").json()["legs"][0][
            "booking"
        ] is None
    finally:
        api.delete(f"/api/v1/journeys/{journey_id}")


def test_confirm_boarding_requires_booking_and_confirm_flag(api, db):
    journey = _create_journey(api, name="M5 confirm journey")
    journey_id = journey["id"]
    leg_id = journey["legs"][0]["id"]
    try:
        no_booking = api.post(
            f"/api/v1/journeys/{journey_id}/legs/{leg_id}/boarding/confirm",
            json={"confirm": True},
        )
        assert no_booking.status_code == 422
        assert no_booking.json()["error"]["code"] == "booking_required"

        assert (
            api.put(
                f"/api/v1/journeys/{journey_id}/legs/{leg_id}/booking",
                json={"travel_class": "3A", "coach": "B4", "berth_number": 64},
            ).status_code
            == 200
        )
        no_confirm = api.post(
            f"/api/v1/journeys/{journey_id}/legs/{leg_id}/boarding/confirm",
            json={"confirm": False},
        )
        assert no_confirm.status_code == 422
        assert no_confirm.json()["error"]["code"] == "confirmation_required"

        confirmed = api.post(
            f"/api/v1/journeys/{journey_id}/legs/{leg_id}/boarding/confirm",
            json={"confirm": True},
        )
        assert confirmed.status_code == 200, confirmed.text
        body = confirmed.json()
        assert body["notifications_created"] == 1
        assert body["boarding"]["legs"][0]["status"] == "confirmed"
        assert body["boarding"]["legs"][0]["booking"]["berth"]["number"] == 64
        assert body["journey"]["legs"][0]["boarding_confirmed_at"] is not None
        # Intermediate leg boarding keeps monitoring active.
        assert body["journey"]["monitoring_state"] in {"not_monitored", "active", "disrupted"}

        titles = [
            item["title"]
            for item in api.get("/api/v1/notifications?limit=100").json()["items"]
            if item["journey_id"] == journey_id
        ]
        assert any("Boarding confirmed" in title for title in titles)

        # Confirming again is idempotent (no duplicate notification).
        again = api.post(
            f"/api/v1/journeys/{journey_id}/legs/{leg_id}/boarding/confirm",
            json={"confirm": True},
        )
        assert again.status_code == 200
        assert again.json()["notifications_created"] == 0

        # Editing the booking clears the confirmation.
        changed = api.put(
            f"/api/v1/journeys/{journey_id}/legs/{leg_id}/booking",
            json={"travel_class": "3A", "coach": "B1", "berth_number": 7},
        )
        assert changed.status_code == 200, changed.text
        assert changed.json()["legs"][0]["status"] == "selected"
        assert changed.json()["legs"][0]["booking"]["boarding_confirmed_at"] is None
    finally:
        db.rollback()
        api.delete(f"/api/v1/journeys/{journey_id}")


def test_final_leg_boarding_stops_alerts_and_background_monitoring(api, db):
    journey = _create_journey(api, name="M5 final boarding journey")
    journey_id = journey["id"]
    final_leg_id = journey["legs"][1]["id"]
    try:
        assert (
            api.post(f"/api/v1/journeys/{journey_id}/monitoring/activate").status_code == 200
        )
        assert (
            api.put(
                f"/api/v1/journeys/{journey_id}/legs/{final_leg_id}/booking",
                json={"travel_class": "3A", "coach": "B3", "berth_number": 12},
            ).status_code
            == 200
        )
        confirmed = api.post(
            f"/api/v1/journeys/{journey_id}/legs/{final_leg_id}/boarding/confirm",
            json={"confirm": True},
        )
        assert confirmed.status_code == 200, confirmed.text
        body = confirmed.json()
        assert body["journey"]["monitoring_state"] == "completed"
        assert body["boarding"]["legs"][1]["status"] == "confirmed"

        # Run monitoring cycles: completed journeys are not polled and no new risk alerts appear.
        from app.services.monitoring_scheduler import run_monitoring_cycle

        user = ensure_demo_user(db)
        before = len(
            [
                item
                for item in api.get("/api/v1/notifications?limit=100").json()["items"]
                if item["journey_id"] == journey_id
            ]
        )
        summary = run_monitoring_cycle(
            db, now=datetime.now(UTC), force=True, user_id=user.id
        )
        assert summary.errors == 0
        after = len(
            [
                item
                for item in api.get("/api/v1/notifications?limit=100").json()["items"]
                if item["journey_id"] == journey_id
            ]
        )
        assert after == before
        assert str(UUID(journey_id)) not in {
            str(item) for item in summary.refreshed_journey_ids
        }
    finally:
        db.rollback()
        api.delete(f"/api/v1/journeys/{journey_id}")


def test_boarding_isolation_and_replan_invalidates_booking(api, db):
    journey = _create_journey(api, name="M5 replan booking journey")
    journey_id = journey["id"]
    leg_id = journey["legs"][1]["id"]
    other_headers = _other_user("m5.isolation@example.com")
    try:
        # Another user cannot read, edit or confirm boarding for this journey.
        assert (
            api.get(f"/api/v1/journeys/{journey_id}/boarding", headers=other_headers).status_code
            == 404
        )
        assert (
            api.put(
                f"/api/v1/journeys/{journey_id}/legs/{leg_id}/booking",
                json={"travel_class": "3A", "coach": "B1", "berth_number": 1},
                headers=other_headers,
            ).status_code
            == 404
        )
        assert (
            api.post(
                f"/api/v1/journeys/{journey_id}/legs/{leg_id}/boarding/confirm",
                json={"confirm": True},
                headers=other_headers,
            ).status_code
            == 404
        )
        # Wrong leg id is rejected.
        wrong_leg = api.put(
            f"/api/v1/journeys/{journey_id}/legs/{UUID(int=1)}/booking",
            json={"travel_class": "3A", "coach": "B1", "berth_number": 1},
        )
        assert wrong_leg.status_code == 404

        saved = api.put(
            f"/api/v1/journeys/{journey_id}/legs/{leg_id}/booking",
            json={
                "travel_class": "3A",
                "coach": "B2",
                "berth_number": 22,
            },
        )
        assert saved.status_code == 200, saved.text

        # Delay makes the connection high risk; Rescue Mode replans the onward leg.
        assert (
            api.post(
                f"/api/v1/simulation/journeys/{journey_id}/delay", json={"delay_minutes": 75}
            ).status_code
            == 200
        )
        rescue = api.get(f"/api/v1/journeys/{journey_id}/rescue").json()
        connection = rescue["connections"][0]
        alternative = connection["analysis"]["alternatives"][0]
        replanned = api.post(
            f"/api/v1/journeys/{journey_id}/rescue/replan",
            json={
                "analysis_id": connection["analysis"]["id"],
                "alternative_id": alternative["id"],
                "confirm": True,
            },
        )
        assert replanned.status_code == 200, replanned.text
        body = replanned.json()
        invalidated = body["replan"]["invalidated_booking"]
        assert invalidated["status"] == "invalidated"
        assert invalidated["cleared_booking_fields"]["booking_coach"] == "B2"
        assert invalidated["cleared_booking_fields"]["booking_seat"] == 22
        boarding = api.get(f"/api/v1/journeys/{journey_id}/boarding").json()
        new_leg = next(item for item in boarding["legs"] if item["sequence"] == 1)
        assert new_leg["booking"] is None
        assert new_leg["status"] == "not_set"
        assert new_leg["train_number"] == alternative["train"]["number"]
        with SessionLocal() as session:
            leg_row = session.scalar(select(JourneyLeg).where(JourneyLeg.id == UUID(leg_id)))
            assert leg_row is not None
            assert leg_row.booking_coach is None
            assert leg_row.boarding_confirmed_at is None
    finally:
        api.delete(f"/api/v1/journeys/{journey_id}")
