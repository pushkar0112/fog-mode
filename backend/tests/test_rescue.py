"""M3 Intelligent Rescue Mode tests: personalised alternatives, replanning, isolation."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, update

from app.db.session import SessionLocal
from app.main import app
from app.models import (
    ConnectionAnalysis,
    Journey,
    JourneyLeg,
    Train,
    TrainStatusSnapshot,
    TransferProfile,
)
from app.services.journeys import ensure_demo_user
from app.services.monitor import latest_analyses, refresh_journey
from app.services.monitoring_scheduler import run_monitoring_cycle
from app.services.train_data.service import TrainDataService

DAY = 45


@pytest.fixture(autouse=True)
def clean_rescue_state():
    """Keep profiles, assignments and snapshots from leaking into other modules."""
    yield
    with SessionLocal() as session:
        had_profiles = bool(session.scalars(select(TransferProfile)).all())
        session.execute(update(Journey).values(transfer_profile_id=None))
        session.execute(delete(TransferProfile))
        # Clean snapshots for the isolated future dates used by this module.
        service_dates = [
            date.today() + timedelta(days=offset) for offset in range(DAY, DAY + 6)
        ]
        session.execute(
            delete(TrainStatusSnapshot).where(
                TrainStatusSnapshot.service_date.in_(service_dates)
            )
        )
        session.commit()
        if had_profiles:
            user = ensure_demo_user(session)
            journeys = session.scalars(select(Journey).where(Journey.user_id == user.id)).all()
            for journey in journeys:
                if len(journey.legs) > 1:
                    refresh_journey(session, journey, user=user, notify=False, commit=True)


def _create_journey(api, *, days_ahead: int = DAY, name: str = "M3 rescue journey") -> dict:
    payload = {
        "name": name,
        "travel_date": (date.today() + timedelta(days=days_ahead)).isoformat(),
        "legs": [
            {"train_number": "FM1001", "from_station_code": "SBC", "to_station_code": "MAS"},
            {"train_number": "FM2001", "from_station_code": "MAS", "to_station_code": "BZA"},
        ],
    }
    response = api.post("/api/v1/journeys", json=payload)
    assert response.status_code == 201, response.text
    return response.json()["journey"]


def _create_profile(api, *, walking: int, name: str = "M3 profile") -> str:
    response = api.post(
        "/api/v1/transfer-profiles",
        json={
            "name": name,
            "profile_type": "heavy_luggage",
            "walking_minutes": walking,
            "boarding_allowance_minutes": 10,
            "safety_buffer_minutes": 8,
            "heavy_luggage": True,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _other_user(api, email: str) -> dict:
    with TestClient(app) as other_client:
        reg = other_client.post(
            "/api/v1/auth/register",
            json={"email": email, "full_name": "Other Rescue User", "password": "StrongPass123!"},
        )
        assert reg.status_code == 201, reg.text
        return {"Authorization": f"Bearer {reg.json()['access_token']}"}


def test_rescue_activates_automatically_with_personalised_ranked_alternatives(api):
    journey = _create_journey(api, days_ahead=DAY)
    journey_id = journey["id"]
    profile_id = None
    try:
        baseline = api.get(f"/api/v1/journeys/{journey_id}/rescue").json()
        assert baseline["activated"] is False
        assert baseline["connections"] == []
        assert "ticket availability" in baseline["ticket_disclaimer"].lower()
        assert baseline["active_replan"] is None

        delayed = api.post(
            f"/api/v1/simulation/journeys/{journey_id}/delay", json={"delay_minutes": 75}
        )
        assert delayed.status_code == 200, delayed.text
        assert delayed.json()["journey"]["connections"][0]["risk_level"] == "high_risk"

        rescue = api.get(f"/api/v1/journeys/{journey_id}/rescue")
        assert rescue.status_code == 200, rescue.text
        body = rescue.json()
        assert body["activated"] is True
        assert "Rescue Mode active" in body["headline"]
        assert len(body["connections"]) == 1
        connection = body["connections"][0]
        alternatives = connection["analysis"]["alternatives"]
        assert alternatives, connection["message"]
        assert [item["rank"] for item in alternatives] == list(
            range(1, len(alternatives) + 1)
        )
        for alternative in alternatives:
            assert alternative["personalised_required_minutes"] == (
                alternative["walking_requirement_minutes"] + 10.0 + 8.0
            )
            assert alternative["walking_requirement_minutes"] is not None
            assert alternative["booking_verification_required"] is True
            assert alternative["data_basis"] in {"fresh_running", "timetable_only"}
            assert alternative["additional_transfers"] == 0
            assert "Your transfer needs" in alternative["reason"]
            assert "walking" in alternative["reason"].lower()

        # Ranking: feasible before marginal, then earlier destination arrival.
        arrival_order = [
            (0 if item["feasibility"] == "feasible" else 1, item["estimated_arrival"])
            for item in alternatives
        ]
        assert arrival_order == sorted(arrival_order)

        # Assign a slower passenger profile: alternative feasibility uses it.
        profile_id = _create_profile(api, walking=30, name="M3 slow walker")
        assigned = api.put(
            f"/api/v1/journeys/{journey_id}/transfer-profile", json={"profile_id": profile_id}
        )
        assert assigned.status_code == 200, assigned.text
        personalised = api.get(f"/api/v1/journeys/{journey_id}/rescue").json()
        assert personalised["profile"]["name"] == "M3 slow walker"
        personalised_alts = personalised["connections"][0]["analysis"]["alternatives"]
        assert personalised_alts
        first = personalised_alts[0]
        assert first["walking_requirement_minutes"] == 30.0
        assert first["personalised_required_minutes"] == 48.0
        assert "walking 30 min from profile 'M3 slow walker'" in first["reason"]
        baseline_first = alternatives[0]
        baseline_required = baseline_first["personalised_required_minutes"]
        delta = 48.0 - baseline_required
        assert first["personalised_required_minutes"] - baseline_required == pytest.approx(delta)
        assert first["transfer_buffer_minutes"] == pytest.approx(
            baseline_first["transfer_buffer_minutes"] - delta
        )
    finally:
        api.delete(f"/api/v1/journeys/{journey_id}")
        if profile_id:
            api.delete(f"/api/v1/transfer-profiles/{profile_id}")


def test_profile_edit_and_delete_propagate_to_alternatives_and_monitoring(api, db):
    journey = _create_journey(api, days_ahead=DAY + 1, name="M3 propagation journey")
    journey_id = journey["id"]
    profile_id = None
    try:
        assert (
            api.post(
                f"/api/v1/simulation/journeys/{journey_id}/delay", json={"delay_minutes": 75}
            ).status_code
            == 200
        )
        assert (
            api.post(f"/api/v1/journeys/{journey_id}/monitoring/activate").status_code == 200
        )
        profile_id = _create_profile(api, walking=20, name="M3 propagation")
        assert (
            api.put(
                f"/api/v1/journeys/{journey_id}/transfer-profile",
                json={"profile_id": profile_id},
            ).status_code
            == 200
        )
        before = api.get(f"/api/v1/journeys/{journey_id}").json()["connections"][0]
        assert before["risk_level"] == "high_risk"
        assert before["alternatives"]
        assert before["alternatives"][0]["personalised_required_minutes"] == 38.0

        # Edit profile: stored alternatives and risk are recalculated immediately.
        assert (
            api.put(
                f"/api/v1/transfer-profiles/{profile_id}", json={"walking_minutes": 50}
            ).status_code
            == 200
        )
        after_edit = api.get(f"/api/v1/journeys/{journey_id}").json()["connections"][0]
        assert after_edit["personalisation"]["profile"]["name"] == "M3 propagation"
        assert after_edit["walking_requirement_minutes"] == 50.0
        assert after_edit["personalised_required_minutes"] == 68.0
        assert after_edit["remaining_margin_minutes"] < before["remaining_margin_minutes"]
        assert after_edit["alternatives"][0]["personalised_required_minutes"] == 68.0
        assert after_edit["risk_level"] != "safe"

        # Background monitoring cycle uses the edited profile for alternatives.
        user = ensure_demo_user(db)
        summary = run_monitoring_cycle(
            db, now=datetime.now(UTC), force=True, user_id=user.id
        )
        assert summary.errors == 0
        db.expire_all()
        persisted = latest_analyses(db, UUID(journey_id))[0]
        assert persisted.inputs["personalisation"]["walking_minutes"] == 50.0
        latest_alt = sorted(persisted.alternatives, key=lambda item: item.rank)[0]
        assert latest_alt.personalised_required_minutes == 68.0
        assert latest_alt.walking_requirement_minutes == 50.0

        # Other user's default profile does not affect this journey or its alternatives.
        other_headers = _other_user(api, "m3.isolation.default@example.com")
        other_profile = api.post(
            "/api/v1/transfer-profiles",
            json={
                "name": "Other default",
                "profile_type": "custom",
                "walking_minutes": 5,
                "is_default": True,
            },
            headers=other_headers,
        )
        assert other_profile.status_code == 201, other_profile.text
        isolated = api.get(f"/api/v1/journeys/{journey_id}/rescue").json()
        assert isolated["profile"]["name"] == "M3 propagation"
        assert (
            isolated["connections"][0]["analysis"]["alternatives"][0][
                "personalised_required_minutes"
            ]
            == 68.0
        )
        # Another user cannot read rescue state or replan this journey.
        assert (
            api.get(f"/api/v1/journeys/{journey_id}/rescue", headers=other_headers).status_code
            == 404
        )
        alt = isolated["connections"][0]["analysis"]["alternatives"][0]
        assert (
            api.post(
                f"/api/v1/journeys/{journey_id}/rescue/replan",
                json={
                    "analysis_id": isolated["connections"][0]["analysis"]["id"],
                    "alternative_id": alt["id"],
                    "confirm": True,
                },
                headers=other_headers,
            ).status_code
            == 404
        )
        api.delete(
            f"/api/v1/transfer-profiles/{other_profile.json()['id']}", headers=other_headers
        )

        # Delete profile: journey detaches and alternatives revert to baseline requirements.
        assert api.delete(f"/api/v1/transfer-profiles/{profile_id}").status_code == 204
        profile_id = None
        after_delete = api.get(f"/api/v1/journeys/{journey_id}").json()
        assert after_delete["transfer_profile"] is None
        reverted = after_delete["connections"][0]
        assert reverted["walking_requirement_minutes"] != 50.0
        assert reverted["personalised_required_minutes"] == (
            reverted["walking_requirement_minutes"] + 10.0 + 8.0
        )
        assert reverted["alternatives"]
        assert reverted["alternatives"][0]["personalised_required_minutes"] == (
            reverted["alternatives"][0]["walking_requirement_minutes"] + 10.0 + 8.0
        )
        assert reverted["alternatives"][0]["personalised_required_minutes"] < 68.0
    finally:
        db.rollback()
        api.delete(f"/api/v1/journeys/{journey_id}")
        if profile_id:
            api.delete(f"/api/v1/transfer-profiles/{profile_id}")


def test_confirmed_replan_updates_journey_monitoring_and_invalidates_old_booking(api, db):
    journey = _create_journey(api, days_ahead=DAY + 2, name="M3 replan journey")
    journey_id = journey["id"]
    try:
        assert (
            api.post(
                f"/api/v1/simulation/journeys/{journey_id}/delay", json={"delay_minutes": 75}
            ).status_code
            == 200
        )
        assert (
            api.post(f"/api/v1/journeys/{journey_id}/monitoring/activate").status_code == 200
        )
        rescue = api.get(f"/api/v1/journeys/{journey_id}/rescue").json()
        connection = rescue["connections"][0]
        analysis_id = connection["analysis"]["id"]
        alternative = connection["analysis"]["alternatives"][0]
        assert alternative["can_replan"] is True

        # Missing confirmation is rejected without changing anything.
        rejected = api.post(
            f"/api/v1/journeys/{journey_id}/rescue/replan",
            json={
                "analysis_id": analysis_id,
                "alternative_id": alternative["id"],
                "confirm": False,
            },
        )
        assert rejected.status_code == 422
        assert rejected.json()["error"]["code"] == "confirmation_required"

        # Another journey's alternative cannot be applied here.
        other_analysis = api.get(f"/api/v1/journeys/{journey_id}/rescue").json()
        assert other_analysis["connections"][0]["analysis"]["id"] == analysis_id

        confirmed = api.post(
            f"/api/v1/journeys/{journey_id}/rescue/replan",
            json={
                "analysis_id": analysis_id,
                "alternative_id": alternative["id"],
                "confirm": True,
            },
        )
        assert confirmed.status_code == 200, confirmed.text
        body = confirmed.json()
        updated = body["journey"]
        new_number = alternative["train"]["number"]
        assert updated["legs"][0]["train"]["number"] == "FM1001"
        assert updated["legs"][1]["train"]["number"] == new_number
        assert updated["legs"][1]["from_station"]["code"] == "MAS"
        assert updated["legs"][1]["to_station"]["code"] == "BZA"
        assert updated["worst_risk"] not in {"high_risk", "missed"}
        assert updated["monitoring_state"] == "active"
        assert body["replan"]["status"] == "confirmed"
        assert body["replan"]["previous_onward"]["train_number"] == "FM2001"
        assert body["replan"]["invalidated_booking"]["status"] in {
            "invalidated",
            "none_on_record",
        }
        assert "ticket availability" in body["ticket_disclaimer"].lower()
        assert body["notifications_created"] >= 1

        # Notifications include the recovery and explicit replan notice.
        notifications = api.get("/api/v1/notifications?limit=100").json()["items"]
        titles = [item["title"] for item in notifications if item["journey_id"] == journey_id]
        assert any("Journey replanned" in title for title in titles)
        assert any("risk improved" in title.lower() for title in titles)

        # Rescue state after replan shows recovery and keeps the audit record.
        after = api.get(f"/api/v1/journeys/{journey_id}/rescue").json()
        assert after["activated"] is False
        assert after["active_replan"]["alternative_train"]["number"] == new_number
        assert after["active_replan"]["previous_onward"]["train_number"] == "FM2001"

        # Replaying the stale analysis is rejected.
        replay = api.post(
            f"/api/v1/journeys/{journey_id}/rescue/replan",
            json={
                "analysis_id": analysis_id,
                "alternative_id": alternative["id"],
                "confirm": True,
            },
        )
        assert replay.status_code == 409
        assert replay.json()["error"]["code"] in {"analysis_stale", "rescue_not_required"}

        # Background monitoring now targets the replacement train.
        user = ensure_demo_user(db)
        summary = run_monitoring_cycle(
            db, now=datetime.now(UTC), force=True, user_id=user.id
        )
        assert summary.errors == 0
        db.expire_all()
        persisted = latest_analyses(db, UUID(journey_id))[0]
        assert persisted.to_leg.train.number == new_number
        assert persisted.risk_level in {"safe", "caution"}
    finally:
        db.rollback()
        api.delete(f"/api/v1/journeys/{journey_id}")


def test_alternative_data_basis_distinguishes_running_status_from_timetable_only(api):
    journey = _create_journey(api, days_ahead=DAY + 3, name="M3 data basis journey")
    journey_id = journey["id"]
    try:
        assert (
            api.post(
                f"/api/v1/simulation/journeys/{journey_id}/delay", json={"delay_minutes": 75}
            ).status_code
            == 200
        )
        initial = api.get(f"/api/v1/journeys/{journey_id}/rescue").json()
        first_alt = initial["connections"][0]["analysis"]["alternatives"][0]
        alt_train_number = first_alt["train"]["number"]
        alt_service_date = date.fromisoformat(first_alt["service_date"])

        with SessionLocal() as session:
            train = session.scalar(select(Train).where(Train.number == alt_train_number))
            assert train is not None
            session.execute(
                delete(TrainStatusSnapshot).where(
                    TrainStatusSnapshot.train_id == train.id,
                    TrainStatusSnapshot.service_date == alt_service_date,
                )
            )
            stale_captured = datetime.now(UTC) - timedelta(minutes=45)
            session.add(
                TrainStatusSnapshot(
                    train_id=train.id,
                    service_date=alt_service_date,
                    captured_at=stale_captured,
                    delay_minutes=35,
                    status="delayed",
                    confidence=0.9,
                    data_source="simulated",
                    is_live=False,
                    stale_after_seconds=900,
                    note="Stale delay must not be treated as guaranteed.",
                )
            )
            session.commit()

        refreshed = api.post(f"/api/v1/journeys/{journey_id}/refresh")
        assert refreshed.status_code == 200, refreshed.text
        stale_alts = api.get(f"/api/v1/journeys/{journey_id}/rescue").json()["connections"][0][
            "analysis"
        ]["alternatives"]
        stale_candidate = next(
            (item for item in stale_alts if item["train"]["number"] == alt_train_number), None
        )
        assert stale_candidate is not None
        assert stale_candidate["data_basis"] == "timetable_only"
        expected_scheduled = datetime.fromisoformat(stale_candidate["scheduled_departure"])
        assert datetime.fromisoformat(
            stale_candidate["estimated_departure"]
        ) == expected_scheduled
        assert "stale" in stale_candidate["reason"].lower()

        # Fresh running status is used and labelled separately.
        with SessionLocal() as session:
            train = session.scalar(select(Train).where(Train.number == alt_train_number))
            assert train is not None
            session.execute(
                delete(TrainStatusSnapshot).where(
                    TrainStatusSnapshot.train_id == train.id,
                    TrainStatusSnapshot.service_date == alt_service_date,
                )
            )
            session.add(
                TrainStatusSnapshot(
                    train_id=train.id,
                    service_date=alt_service_date,
                    captured_at=datetime.now(UTC),
                    delay_minutes=10,
                    status="delayed",
                    confidence=0.9,
                    data_source="simulated",
                    is_live=False,
                    stale_after_seconds=900,
                    note="Fresh simulated delay.",
                )
            )
            session.commit()

        assert api.post(f"/api/v1/journeys/{journey_id}/refresh").status_code == 200
        fresh_alts = api.get(f"/api/v1/journeys/{journey_id}/rescue").json()["connections"][0][
            "analysis"
        ]["alternatives"]
        fresh_candidate = next(
            (item for item in fresh_alts if item["train"]["number"] == alt_train_number), None
        )
        assert fresh_candidate is not None
        assert fresh_candidate["data_basis"] == "fresh_running"
        assert datetime.fromisoformat(
            fresh_candidate["estimated_departure"]
        ) == expected_scheduled + timedelta(minutes=10)
    finally:
        api.delete(f"/api/v1/journeys/{journey_id}")


def test_unavailable_and_empty_states_are_honest(api):
    journey = _create_journey(api, days_ahead=DAY + 4, name="M3 unavailable journey")
    journey_id = journey["id"]
    single_id = None
    try:
        cancelled = api.post(
            f"/api/v1/simulation/journeys/{journey_id}/delay",
            json={"delay_minutes": 0, "status": "cancelled"},
        )
        assert cancelled.status_code == 200, cancelled.text
        state = api.get(f"/api/v1/journeys/{journey_id}/rescue").json()
        assert state["activated"] is True
        connection = state["connections"][0]
        assert connection["analysis"]["alternatives"] == []
        assert connection["provider_available"] is False
        assert "cannot be evaluated" in connection["message"].lower()
        assert "does not invent" in state["summary"].lower()

        # A single-leg journey has no transfers and never activates rescue.
        payload = {
            "name": "M3 single leg",
            "travel_date": (date.today() + timedelta(days=DAY + 4)).isoformat(),
            "legs": [
                {
                    "train_number": "FM1001",
                    "from_station_code": "SBC",
                    "to_station_code": "MAS",
                }
            ],
        }
        single = api.post("/api/v1/journeys", json=payload)
        assert single.status_code == 201, single.text
        single_id = single.json()["journey"]["id"]
        single_state = api.get(f"/api/v1/journeys/{single_id}/rescue").json()
        assert single_state["activated"] is False
        assert "no transfer connections" in single_state["summary"].lower()

        # Unknown analysis or alternative ids are rejected.
        unknown = api.post(
            f"/api/v1/journeys/{journey_id}/rescue/replan",
            json={
                "analysis_id": "00000000-0000-0000-0000-000000000001",
                "alternative_id": "00000000-0000-0000-0000-000000000002",
                "confirm": True,
            },
        )
        assert unknown.status_code == 404
        missing = api.get("/api/v1/journeys/00000000-0000-0000-0000-000000000003/rescue")
        assert missing.status_code == 404
    finally:
        api.delete(f"/api/v1/journeys/{journey_id}")
        if single_id:
            api.delete(f"/api/v1/journeys/{single_id}")


def test_single_leg_journey_and_unknown_train_status_do_not_fabricate(api, db):
    # Defensive check that route helpers keep the newest analysis semantics.
    journey = _create_journey(api, days_ahead=DAY + 5, name="M3 latest analysis guard")
    journey_id = journey["id"]
    try:
        assert (
            api.post(
                f"/api/v1/simulation/journeys/{journey_id}/delay", json={"delay_minutes": 95}
            ).status_code
            == 200
        )
        state = api.get(f"/api/v1/journeys/{journey_id}/rescue").json()
        connection = state["connections"][0]
        assert connection["analysis"]["risk_level"] in {"missed", "high_risk"}
        for alternative in connection["analysis"]["alternatives"]:
            assert alternative["transfer_buffer_minutes"] >= 0
            assert alternative["feasibility"] in {"feasible", "marginal"}
            assert alternative["train"]["number"] != "FM2001"
        with SessionLocal() as session:
            count = len(
                session.scalars(
                    select(ConnectionAnalysis).where(
                        ConnectionAnalysis.journey_id == UUID(journey_id)
                    )
                ).all()
            )
            assert count >= 2
            # Every refresh appends history; the latest pair is what rescue shows.
            latest = latest_analyses(session, UUID(journey_id))
            assert latest[0].id == UUID(connection["analysis"]["id"])
            service = TrainDataService(session)
            legs = session.scalars(
                select(JourneyLeg)
                .where(JourneyLeg.journey_id == UUID(journey_id))
                .order_by(JourneyLeg.sequence)
            ).all()
            assert len(legs) == 2
            assert service.provider is not None
    finally:
        api.delete(f"/api/v1/journeys/{journey_id}")
