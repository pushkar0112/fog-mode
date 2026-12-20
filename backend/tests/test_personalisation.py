"""M2 personalised connection intelligence tests."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, update

from app.core.config import settings
from app.core.constants import RiskLevel
from app.db.session import SessionLocal
from app.main import app
from app.models import Journey, TransferProfile
from app.services.journeys import ensure_demo_user
from app.services.monitor import refresh_journey
from app.services.personalisation import resolve_requirements
from app.services.risk_engine.engine import evaluate_connection, thresholds_from_settings
from app.services.risk_engine.types import ConnectionRiskContext, RiskThresholds

IST = ZoneInfo("Asia/Kolkata")
NOW = datetime(2026, 12, 20, 12, 0, tzinfo=IST)
SCHEDULED_ARRIVAL = datetime(2026, 12, 20, 11, 30, tzinfo=IST)
ESTIMATED_ARRIVAL = datetime(2026, 12, 20, 12, 15, tzinfo=IST)  # 45 min delay
DEPARTURE = datetime(2026, 12, 20, 13, 0, tzinfo=IST)


@pytest.fixture(autouse=True)
def clean_profiles():
    """Keep profile rows and journey assignments from leaking into other test modules."""
    yield
    with SessionLocal() as session:
        had_profiles = bool(session.scalars(select(TransferProfile)).all())
        session.execute(update(Journey).values(transfer_profile_id=None))
        session.execute(delete(TransferProfile))
        session.commit()
        if had_profiles:
            # Restore seeded journeys to the legacy (no-profile) baseline so later
            # test modules see the same state as before this module ran.
            user = ensure_demo_user(session)
            journeys = session.scalars(select(Journey).where(Journey.user_id == user.id)).all()
            for journey in journeys:
                if len(journey.legs) > 1:
                    refresh_journey(session, journey, user=user, notify=False, commit=True)


def _context(
    *,
    walking: float | None = 12,
    boarding: int = 10,
    safety: float = 8,
    estimated_arrival: datetime | None = ESTIMATED_ARRIVAL,
    departure: datetime = DEPARTURE,
    captured_at: datetime | None = NOW - timedelta(seconds=30),
    transfer_source: str = "profile_walking_estimate",
    provider_confidence: float | None = 0.9,
    from_platform: str | None = "7",
    to_platform: str | None = "3",
    **overrides,
) -> ConnectionRiskContext:
    values = dict(
        first_train_number="FM1001",
        connecting_train_number="FM2001",
        interchange_station_code="MAS",
        interchange_station_name="MGR Chennai Central",
        first_train_scheduled_arrival=SCHEDULED_ARRIVAL,
        first_train_estimated_arrival=estimated_arrival,
        connecting_scheduled_departure=departure,
        boarding_cutoff_minutes=boarding,
        platform_transfer_minutes=walking,
        transfer_source=transfer_source,
        safety_buffer_minutes=safety,
        from_platform=from_platform,
        to_platform=to_platform,
        data_captured_at=captured_at,
        data_source="simulated",
        is_live=False,
        provider_confidence=provider_confidence,
        now=NOW,
    )
    values.update(overrides)
    return ConnectionRiskContext(**values)


def test_signature_demo_two_passengers_same_train_and_delay():
    thresholds = thresholds_from_settings()
    passenger_a = evaluate_connection(_context(walking=12), thresholds)
    passenger_b = evaluate_connection(_context(walking=30), thresholds)

    # Passenger A: 45 available, 12 walk + 10 boarding + 8 safety = 30 required, +15 margin.
    assert passenger_a.available_transfer_minutes == 45.0
    assert passenger_a.breakdown["calculation"]["personalised_required_minutes"] == 30.0
    assert passenger_a.connection_buffer_minutes == 15.0
    assert passenger_a.breakdown["calculation"]["remaining_margin_minutes"] == 15.0
    assert passenger_a.risk_level is RiskLevel.CAUTION
    assert passenger_a.breakdown["delay_tolerance"]["additional_delay_tolerance_minutes"] == 15.0
    assert (
        passenger_a.breakdown["delay_tolerance"]["delay_tolerance_before_high_risk_minutes"]
        == 10.0
    )

    # Passenger B: same 45 available, 30 walk + 10 boarding + 8 safety = 48 required, -3 margin.
    assert passenger_b.available_transfer_minutes == 45.0
    assert passenger_b.breakdown["calculation"]["personalised_required_minutes"] == 48.0
    assert passenger_b.connection_buffer_minutes == -3.0
    assert passenger_b.risk_level is RiskLevel.HIGH_RISK
    assert passenger_b.breakdown["delay_tolerance"]["additional_delay_tolerance_minutes"] == 0.0
    assert passenger_a.risk_level is not passenger_b.risk_level


def test_no_double_counting_walking_overrides_provider_estimate():
    provider_estimate = 12.0
    requirements = resolve_requirements(
        profile=TransferProfile(
            name="Heavy luggage",
            profile_type="heavy_luggage",
            walking_minutes=30,
            boarding_allowance_minutes=10,
            safety_buffer_minutes=8,
            heavy_luggage=True,
        ),
        provider_walking_minutes=provider_estimate,
        provider_transfer_source="platform_matrix",
        user_safety_buffer_minutes=14,
    )
    # Override replaces the provider value; it is never added to it.
    assert requirements.walking_minutes == 30.0
    assert requirements.walking_minutes != provider_estimate + 30.0
    assert requirements.walking_origin == "profile"
    assert requirements.provider_walking_minutes == provider_estimate
    assert requirements.boarding_allowance_minutes == 10
    assert requirements.safety_buffer_minutes == 8.0
    assert requirements.to_dict()["walking_overridden"] is True
    assert any("never added" in line for line in requirements.explanation)


def test_missing_profile_values_use_provider_and_saved_preferences():
    requirements = resolve_requirements(
        profile=TransferProfile(
            name="Family",
            profile_type="family_with_children",
            walking_minutes=None,
            boarding_allowance_minutes=None,
            safety_buffer_minutes=None,
            has_children=True,
        ),
        provider_walking_minutes=12.0,
        provider_transfer_source="platform_matrix",
        user_safety_buffer_minutes=14,
    )
    assert requirements.walking_minutes == 12.0
    assert requirements.walking_origin == "provider"
    assert requirements.walking_source == "platform_matrix"
    assert requirements.boarding_allowance_minutes == settings.risk_boarding_cutoff_minutes
    assert requirements.boarding_origin == "system_default"
    assert requirements.safety_buffer_minutes == 14.0
    assert requirements.safety_origin == "user_preference"
    # Flags never change required time automatically.
    assert any(
        "never change your required time automatically" in tip
        for tip in requirements.explanation
    )


def test_flags_alone_do_not_change_risk():
    thresholds = RiskThresholds(caution_buffer_minutes=20, high_risk_buffer_minutes=5)
    baseline = evaluate_connection(_context(walking=12), thresholds)
    flagged_context = _context(
        walking=12,
        personalisation={
            "profile": {
                "name": "Reduced mobility",
                "profile_type": "reduced_mobility",
                "walking_minutes": 12,
                "flags": ["Reduced mobility"],
            }
        },
    )
    flagged = evaluate_connection(flagged_context, thresholds)
    assert flagged.risk_level is baseline.risk_level
    assert flagged.connection_buffer_minutes == baseline.connection_buffer_minutes


def test_both_trains_delayed_increases_margin():
    thresholds = thresholds_from_settings()
    delayed_connecting = DEPARTURE + timedelta(minutes=20)
    passenger_a = evaluate_connection(
        _context(walking=12, departure=delayed_connecting), thresholds
    )
    passenger_b = evaluate_connection(
        _context(walking=30, departure=delayed_connecting), thresholds
    )
    assert passenger_a.available_transfer_minutes == 65.0
    assert passenger_a.connection_buffer_minutes == 35.0
    assert passenger_a.risk_level is RiskLevel.SAFE
    assert passenger_b.connection_buffer_minutes == 17.0
    assert passenger_b.risk_level is RiskLevel.CAUTION


def test_on_time_connection_is_safe_for_both_profiles():
    thresholds = thresholds_from_settings()
    on_time = datetime(2026, 12, 20, 11, 30, tzinfo=IST)
    passenger_a = evaluate_connection(_context(walking=12, estimated_arrival=on_time), thresholds)
    passenger_b = evaluate_connection(_context(walking=30, estimated_arrival=on_time), thresholds)
    assert passenger_a.available_transfer_minutes == 90.0
    assert passenger_a.connection_buffer_minutes == 60.0
    assert passenger_a.risk_level is RiskLevel.SAFE
    assert passenger_b.connection_buffer_minutes == 42.0
    assert passenger_b.risk_level is RiskLevel.SAFE


def test_unknown_inputs_stay_unknown_and_have_zero_delay_tolerance():
    thresholds = thresholds_from_settings()
    stale = evaluate_connection(
        _context(captured_at=NOW - timedelta(minutes=40)), thresholds
    )
    assert stale.risk_level is RiskLevel.UNKNOWN
    assert stale.breakdown["delay_tolerance"]["additional_delay_tolerance_minutes"] == 0.0
    assert stale.breakdown["delay_tolerance"]["delay_tolerance_before_high_risk_minutes"] == 0.0

    missing_timestamp = evaluate_connection(_context(captured_at=None), thresholds)
    assert missing_timestamp.risk_level is RiskLevel.UNKNOWN
    missing_tolerance = missing_timestamp.breakdown["delay_tolerance"]
    assert missing_tolerance["additional_delay_tolerance_minutes"] == 0.0

    missing_walking = evaluate_connection(
        _context(walking=None, transfer_source="unknown_station"), thresholds
    )
    assert missing_walking.risk_level is RiskLevel.UNKNOWN

    cancelled = evaluate_connection(_context(first_train_cancelled=True), thresholds)
    assert cancelled.risk_level is RiskLevel.MISSED
    assert cancelled.breakdown["delay_tolerance"]["additional_delay_tolerance_minutes"] == 0.0


def test_profile_walking_resolves_when_provider_has_no_estimate():
    thresholds = thresholds_from_settings()
    context = _context(
        walking=20,
        transfer_source="profile_walking_estimate",
        from_platform=None,
        to_platform=None,
    )
    assessment = evaluate_connection(context, thresholds)
    # Walking is known from the profile even without platforms; missing platform data
    # lowers confidence and adds a caution reason but does not force UNKNOWN.
    assert assessment.risk_level is RiskLevel.CAUTION
    assert assessment.transfer_minutes == 20.0
    assert any("Platform information is incomplete" in reason for reason in assessment.reasons)


def _compare_payload(**overrides) -> dict:
    now = datetime.now(IST)
    base = now.replace(hour=11, minute=30, second=0, microsecond=0)
    payload = {
        "first_train_number": "FM1001",
        "connecting_train_number": "FM2001",
        "interchange_station_code": "MAS",
        "interchange_station_name": "MGR Chennai Central",
        "first_train_scheduled_arrival": base.isoformat(),
        "first_delay_minutes": 45,
        "connecting_scheduled_departure": (base + timedelta(minutes=90)).isoformat(),
        "connecting_delay_minutes": 0,
        "data_source": "simulated",
        "is_live": False,
        "provider_confidence": 0.9,
        "passengers": [
            {
                "label": "Passenger A",
                "profile_type": "individual",
                "walking_minutes": 12,
                "boarding_allowance_minutes": 10,
                "safety_buffer_minutes": 8,
            },
            {
                "label": "Passenger B",
                "profile_type": "heavy_luggage",
                "walking_minutes": 30,
                "boarding_allowance_minutes": 10,
                "safety_buffer_minutes": 8,
                "heavy_luggage": True,
            },
        ],
    }
    payload.update(overrides)
    return payload


def test_compare_api_runs_actual_backend_for_both_passengers(api):
    response = api.post("/api/v1/connections/compare", json=_compare_payload())
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["available_transfer_minutes"] == 45.0
    assert body["delay_minutes"] == 45
    assert body["estimated_arrival"] != body["scheduled_arrival"]
    passenger_a, passenger_b = body["passengers"]
    assert passenger_a["label"] == "Passenger A"
    assert passenger_a["available_transfer_minutes"] == 45.0
    assert passenger_a["walking_requirement_minutes"] == 12.0
    assert passenger_a["boarding_allowance_minutes"] == 10.0
    assert passenger_a["safety_buffer_minutes"] == 8.0
    assert passenger_a["personalised_required_minutes"] == 30.0
    assert passenger_a["remaining_margin_minutes"] == 15.0
    assert passenger_a["risk_level"] == "caution"
    assert passenger_a["additional_delay_tolerance_minutes"] == 15.0
    assert passenger_a["delay_tolerance_before_high_risk_minutes"] == 10.0

    assert passenger_b["available_transfer_minutes"] == 45.0
    assert passenger_b["walking_requirement_minutes"] == 30.0
    assert passenger_b["personalised_required_minutes"] == 48.0
    assert passenger_b["remaining_margin_minutes"] == -3.0
    assert passenger_b["risk_level"] == "high_risk"
    assert passenger_b["additional_delay_tolerance_minutes"] == 0.0
    assert passenger_b["personalisation"]["walking_overridden"] is True
    assert body["data_source"] == "simulated"


def test_compare_api_marks_stale_data_unknown(api):
    stale = datetime.now(UTC) - timedelta(minutes=40)
    payload = _compare_payload(data_captured_at=stale.isoformat())
    response = api.post("/api/v1/connections/compare", json=payload)
    assert response.status_code == 200, response.text
    for passenger in response.json()["passengers"]:
        assert passenger["risk_level"] == "unknown"
        assert passenger["additional_delay_tolerance_minutes"] == 0.0
        assert any("minutes old" in reason for reason in passenger["reasons"])


def test_compare_api_validation(api):
    bad = _compare_payload()
    bad["passengers"] = bad["passengers"][:1]
    assert api.post("/api/v1/connections/compare", json=bad).status_code == 422
    bad_walk = _compare_payload()
    bad_walk["passengers"][0]["walking_minutes"] = 999
    assert api.post("/api/v1/connections/compare", json=bad_walk).status_code == 422
    naive = _compare_payload()
    naive["first_train_scheduled_arrival"] = "2026-12-20T11:30:00"
    assert api.post("/api/v1/connections/compare", json=naive).status_code == 422


def test_analyze_endpoint_reports_personalised_required_and_margin(api):
    now = datetime.now(IST)
    base = now.replace(hour=11, minute=30, second=0, microsecond=0)
    payload = {
        "first_train_scheduled_arrival": base.isoformat(),
        "first_train_estimated_arrival": (base + timedelta(minutes=45)).isoformat(),
        "connecting_scheduled_departure": (base + timedelta(minutes=90)).isoformat(),
        "platform_transfer_minutes": 30,
        "boarding_cutoff_minutes": 10,
        "safety_buffer_minutes": 8,
        "transfer_source": "profile_walking_estimate",
        "data_captured_at": datetime.now(UTC).isoformat(),
        "data_source": "simulated",
    }
    response = api.post("/api/v1/connections/analyze", json=payload)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["available_transfer_minutes"] == 45.0
    assert body["personalised_required_minutes"] == 48.0
    assert body["remaining_margin_minutes"] == -3.0
    assert body["risk_level"] == "high_risk"
    assert body["additional_delay_tolerance_minutes"] == 0.0


def test_profile_crud_validation_default_and_ownership(api):
    created = api.post(
        "/api/v1/transfer-profiles",
        json={
            "name": "Elderly companion slow pace",
            "profile_type": "elderly_companion",
            "walking_minutes": 24,
            "boarding_allowance_minutes": 12,
            "safety_buffer_minutes": 10,
            "travelling_with_elderly": True,
            "is_default": True,
        },
    )
    assert created.status_code == 201, created.text
    profile = created.json()
    assert profile["is_default"] is True
    assert profile["walking_minutes"] == 24

    second = api.post(
        "/api/v1/transfer-profiles",
        json={"name": "Second default", "profile_type": "custom", "is_default": True},
    )
    assert second.status_code == 201
    listed = api.get("/api/v1/transfer-profiles").json()["items"]
    defaults = [item for item in listed if item["is_default"]]
    assert len(defaults) == 1
    assert defaults[0]["id"] == second.json()["id"]
    assert next(item for item in listed if item["id"] == profile["id"])["is_default"] is False

    # Validation failures.
    for bad in [
        {"name": "", "profile_type": "individual"},
        {"name": "Too slow", "profile_type": "individual", "walking_minutes": 181},
        {"name": "Negative", "profile_type": "individual", "walking_minutes": -1},
        {"name": "Boarding", "profile_type": "individual", "boarding_allowance_minutes": 61},
        {"name": "Safety", "profile_type": "individual", "safety_buffer_minutes": 61},
        {"name": "Unknown type", "profile_type": "athlete"},
    ]:
        assert api.post("/api/v1/transfer-profiles", json=bad).status_code == 422, bad

    # Partial update: null clears an override, but non-nullable fields reject null.
    cleared = api.put(
        f"/api/v1/transfer-profiles/{profile['id']}", json={"walking_minutes": None}
    )
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["walking_minutes"] is None
    null_name = api.put(
        f"/api/v1/transfer-profiles/{profile['id']}", json={"name": None}
    )
    assert null_name.status_code == 422
    assert (
        api.put(
            f"/api/v1/transfer-profiles/{profile['id']}", json={"has_children": None}
        ).status_code
        == 422
    )

    # Another passenger cannot read, modify or delete this profile.
    with TestClient(app) as other_client:
        reg = other_client.post(
            "/api/v1/auth/register",
            json={
                "email": "m2.other.user@example.com",
                "full_name": "Other Passenger",
                "password": "StrongPassword123!",
            },
        )
        assert reg.status_code == 201, reg.text
        token = reg.json()["access_token"]
    other_headers = {"Authorization": f"Bearer {token}"}
    assert api.get("/api/v1/transfer-profiles", headers=other_headers).json()["total"] == 0
    assert (
        api.put(
            f"/api/v1/transfer-profiles/{profile['id']}",
            json={"walking_minutes": 5},
            headers=other_headers,
        ).status_code
        == 404
    )
    assert (
        api.delete(f"/api/v1/transfer-profiles/{profile['id']}", headers=other_headers).status_code
        == 404
    )
    assert (
        api.post(
            f"/api/v1/transfer-profiles/{profile['id']}/default", headers=other_headers
        ).status_code
        == 404
    )

    deleted = api.delete(f"/api/v1/transfer-profiles/{profile['id']}")
    assert deleted.status_code == 204
    assert api.delete(f"/api/v1/transfer-profiles/{second.json()['id']}").status_code == 204


def _create_future_journey(api, *, days_ahead: int, name: str) -> dict:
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


def test_journey_personalisation_assign_clear_and_default(api):
    journey = _create_future_journey(api, days_ahead=31, name="M2 profile journey")
    journey_id = journey["id"]
    profile_id = None
    default_id = None
    try:
        delay = api.post(
            f"/api/v1/simulation/journeys/{journey_id}/delay",
            json={"delay_minutes": 45},
        )
        assert delay.status_code == 200, delay.text
        baseline = delay.json()["journey"]["connections"][0]
        assert baseline["risk_level"] == "caution"
        assert baseline["walking_requirement_minutes"] == 12.0
        assert baseline["personalised_required_minutes"] == 30.0
        assert baseline["remaining_margin_minutes"] == 15.0
        assert delay.json()["journey"]["transfer_profile"] is None
        assert baseline["personalisation"]["walking_origin"] == "provider"

        created = api.post(
            "/api/v1/transfer-profiles",
            json={
                "name": "M2 slower walker",
                "profile_type": "heavy_luggage",
                "walking_minutes": 30,
                "boarding_allowance_minutes": 10,
                "safety_buffer_minutes": 8,
                "heavy_luggage": True,
            },
        )
        assert created.status_code == 201, created.text
        profile_id = created.json()["id"]

        assigned = api.put(
            f"/api/v1/journeys/{journey_id}/transfer-profile",
            json={"profile_id": profile_id},
        )
        assert assigned.status_code == 200, assigned.text
        detail = assigned.json()["journey"]
        assert detail["transfer_profile"]["id"] == profile_id
        assert detail["transfer_profile"]["origin"] == "journey"
        analysis = detail["connections"][0]
        assert analysis["available_transfer_minutes"] == 45.0
        assert analysis["walking_requirement_minutes"] == 30.0
        assert analysis["boarding_allowance_minutes"] == 10.0
        assert analysis["safety_buffer_minutes"] == 8.0
        assert analysis["personalised_required_minutes"] == 48.0
        assert analysis["remaining_margin_minutes"] == -3.0
        assert analysis["risk_level"] == "high_risk"
        assert analysis["additional_delay_tolerance_minutes"] == 0.0
        assert analysis["personalisation"]["walking_overridden"] is True
        assert analysis["personalisation"]["provider_walking_minutes"] == 12.0
        assert analysis["personalisation"]["profile"]["name"] == "M2 slower walker"
        assert any("never added" in line for line in analysis["personalisation"]["explanation"])

        fetched = api.get(f"/api/v1/journeys/{journey_id}/transfer-profile")
        assert fetched.status_code == 200
        assert fetched.json()["origin"] == "journey"

        # Editing the profile recalculates the journey automatically.
        updated = api.put(
            f"/api/v1/transfer-profiles/{profile_id}",
            json={"walking_minutes": 20},
        )
        assert updated.status_code == 200, updated.text
        recalculated = api.get(f"/api/v1/journeys/{journey_id}").json()["connections"][0]
        assert recalculated["walking_requirement_minutes"] == 20.0
        assert recalculated["personalised_required_minutes"] == 38.0
        assert recalculated["remaining_margin_minutes"] == 7.0
        assert recalculated["risk_level"] == "caution"

        # Clearing the assignment falls back to the provider estimate.
        cleared = api.put(
            f"/api/v1/journeys/{journey_id}/transfer-profile", json={"profile_id": None}
        )
        assert cleared.status_code == 200, cleared.text
        fallback = cleared.json()["journey"]["connections"][0]
        assert fallback["walking_requirement_minutes"] == 12.0
        assert fallback["remaining_margin_minutes"] == 15.0
        assert fallback["risk_level"] == "caution"

        # A default profile applies to journeys without an explicit profile.
        default = api.post(
            "/api/v1/transfer-profiles",
            json={
                "name": "M2 default profile",
                "profile_type": "custom",
                "walking_minutes": 20,
                "boarding_allowance_minutes": 10,
                "safety_buffer_minutes": 8,
                "is_default": True,
            },
        )
        assert default.status_code == 201, default.text
        default_id = default.json()["id"]
        default_detail = api.get(f"/api/v1/journeys/{journey_id}").json()
        assert default_detail["transfer_profile"]["id"] == default_id
        assert default_detail["transfer_profile"]["origin"] == "default"
        default_analysis = default_detail["connections"][0]
        # The GET shows the persisted analysis until the next refresh; refresh recomputes.
        refreshed = api.post(f"/api/v1/journeys/{journey_id}/refresh")
        assert refreshed.status_code == 200, refreshed.text
        default_analysis = refreshed.json()["journey"]["connections"][0]
        assert default_analysis["walking_requirement_minutes"] == 20.0
        assert default_analysis["remaining_margin_minutes"] == 7.0
        assert default_analysis["risk_level"] == "caution"

        # A profile from another user cannot be assigned.
        with TestClient(app) as other_client:
            reg = other_client.post(
                "/api/v1/auth/register",
                json={
                    "email": "m2.assign.other@example.com",
                    "full_name": "Other Assign",
                    "password": "StrongPassword123!",
                },
            )
            assert reg.status_code == 201, reg.text
            other_token = reg.json()["access_token"]
        other_profile = api.post(
            "/api/v1/transfer-profiles",
            json={"name": "M2 other", "profile_type": "individual", "walking_minutes": 5},
            headers={"Authorization": f"Bearer {other_token}"},
        )
        assert other_profile.status_code == 201, other_profile.text
        rejected = api.put(
            f"/api/v1/journeys/{journey_id}/transfer-profile",
            json={"profile_id": other_profile.json()["id"]},
        )
        assert rejected.status_code == 404
        api.delete(
            f"/api/v1/transfer-profiles/{other_profile.json()['id']}",
            headers={"Authorization": f"Bearer {other_token}"},
        )

        # Missing profile id is rejected; deleting the default profile restores legacy fallback.
        assert (
            api.put(
                f"/api/v1/journeys/{journey_id}/transfer-profile",
                json={"profile_id": "00000000-0000-0000-0000-000000000000"},
            ).status_code
            == 404
        )
        assert api.delete(f"/api/v1/transfer-profiles/{default_id}").status_code == 204
        default_id = None
        restored = api.get(f"/api/v1/journeys/{journey_id}").json()
        assert restored["transfer_profile"] is None
        restored_analysis = restored["connections"][0]
        assert restored_analysis["walking_requirement_minutes"] == 12.0
        assert restored_analysis["remaining_margin_minutes"] == 15.0
    finally:
        from uuid import UUID

        with SessionLocal() as session:
            session.execute(
                update(Journey)
                .where(Journey.id == UUID(journey_id))
                .values(transfer_profile_id=None)
            )
            session.commit()
        api.delete(f"/api/v1/journeys/{journey_id}")
        for identifier in (profile_id, default_id):
            if identifier:
                api.delete(f"/api/v1/transfer-profiles/{identifier}")


def test_deleting_assigned_profile_detaches_journey(api, db):
    journey = _create_future_journey(api, days_ahead=32, name="M2 delete profile journey")
    journey_id = journey["id"]
    profile_id = None
    try:
        created = api.post(
            "/api/v1/transfer-profiles",
            json={"name": "M2 to delete", "profile_type": "custom", "walking_minutes": 18},
        )
        assert created.status_code == 201
        profile_id = created.json()["id"]
        assigned = api.put(
            f"/api/v1/journeys/{journey_id}/transfer-profile",
            json={"profile_id": profile_id},
        )
        assert assigned.status_code == 200, assigned.text
        assert api.delete(f"/api/v1/transfer-profiles/{profile_id}").status_code == 204
        profile_id = None
        db.expire_all()
        row = db.scalar(select(Journey).where(Journey.id == journey_id))
        assert row.transfer_profile_id is None
        detail = api.get(f"/api/v1/journeys/{journey_id}").json()
        assert detail["transfer_profile"] is None
        assert detail["connections"][0]["walking_requirement_minutes"] == 12.0
    finally:
        api.delete(f"/api/v1/journeys/{journey_id}")
        if profile_id:
            api.delete(f"/api/v1/transfer-profiles/{profile_id}")
