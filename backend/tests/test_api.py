"""API integration tests against the seeded test database."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")


def _journeys(api):
    response = api.get("/api/v1/journeys")
    assert response.status_code == 200
    return response.json()["items"]


def _scenario(api, letter: str) -> dict:
    journey = next(item for item in _journeys(api) if f"Scenario {letter}" in item["name"])
    return journey


def _create_journey(api, *, days_ahead: int, name: str) -> dict:
    payload = {
        "name": name,
        "travel_date": (date.today() + timedelta(days=days_ahead)).isoformat(),
        "legs": [
            {
                "train_number": "FM1001",
                "from_station_code": "SBC",
                "to_station_code": "MAS",
            },
            {
                "train_number": "FM2001",
                "from_station_code": "MAS",
                "to_station_code": "BZA",
            },
        ],
    }
    response = api.post("/api/v1/journeys", json=payload)
    assert response.status_code == 201, response.text
    return response.json()["journey"]


def test_health(api):
    response = api.get("/api/v1/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["database"] == "ok"
    assert body["train_data_mode"] == "simulated"
    assert "simulated" in body["notice"].lower()


def test_station_list_and_search(api):
    response = api.get("/api/v1/stations")
    assert response.status_code == 200
    assert response.json()["total"] >= 10
    response = api.get("/api/v1/stations/search", params={"q": "Chennai"})
    assert response.status_code == 200
    codes = {station["code"] for station in response.json()["items"]}
    assert "MAS" in codes


def test_available_trains_for_planner(api):
    travel_date = (date.today() + timedelta(days=5)).isoformat()
    response = api.get(
        "/api/v1/trains/available",
        params={"source": "MAS", "destination": "BZA", "date": travel_date},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["total"] >= 5
    numbers = {item["train_number"] for item in body["items"]}
    assert {"FM2001", "FM2002", "FM2004"} <= numbers
    assert body["items"][0]["data_source"] == "simulated"


def test_train_detail_and_status_are_labelled_simulated(api):
    detail = api.get("/api/v1/trains/FM1001")
    assert detail.status_code == 200
    assert len(detail.json()["stops"]) == 4
    status = api.get("/api/v1/trains/FM1001/status")
    assert status.status_code == 200
    body = status.json()
    assert body["simulated"] is True
    assert body["is_live"] is False
    assert body["data_source"] == "simulated"
    assert body["data_quality"]["simulated"] is True
    assert len(body["stops"]) == 4


def test_provider_health_endpoint(api):
    response = api.get("/api/v1/providers/health")
    assert response.status_code == 200
    body = response.json()
    assert body["is_live"] is False
    assert body["data_source"] == "simulated"
    assert body["details"]["trains"] >= 1


def test_dashboard_summary_reflects_all_risk_states(api):
    response = api.get("/api/v1/dashboard/summary")
    assert response.status_code == 200
    body = response.json()
    assert body["simulated"] is True
    assert body["provider"]["is_live"] is False
    assert len(body["active_journeys"]) >= 4
    counts = body["counts"]
    assert counts["safe"] >= 1
    assert counts["caution"] >= 1
    assert counts["high_risk"] >= 1
    assert counts["missed"] >= 1
    assert body["user"]["is_demo"] is True
    assert body["recent_notifications"]


def test_scenario_risk_and_alternatives(api):
    journey = _scenario(api, "C")
    risk = api.get(f"/api/v1/journeys/{journey['id']}/risk")
    assert risk.status_code == 200
    body = risk.json()
    assert body["worst_risk"] == "high_risk"
    assert body["connections"][0]["risk_level"] == "high_risk"
    assert body["connections"][0]["reasons"]
    assert body["connections"][0]["breakdown"]["calculation"]
    assert body["connections"][0]["data_source"] == "simulated"

    alternatives = api.get(f"/api/v1/journeys/{journey['id']}/alternatives")
    assert alternatives.status_code == 200
    alt_body = alternatives.json()
    assert alt_body["available"] is True
    assert alt_body["connections"][0]["alternatives"]
    first = alt_body["connections"][0]["alternatives"][0]
    assert first["feasibility"] in {"feasible", "marginal"}
    assert first["data_source"] == "simulated"


def test_safe_scenario_has_no_alternatives_required(api):
    journey = _scenario(api, "A")
    alternatives = api.get(f"/api/v1/journeys/{journey['id']}/alternatives")
    assert alternatives.status_code == 200
    body = alternatives.json()
    assert body["available"] is False
    assert "no high-risk or missed" in body["message"].lower()


def test_analyze_connection_endpoint_all_states(api):
    now = datetime.now(IST)
    base = {
        "first_train_number": "FM1001",
        "connecting_train_number": "FM2001",
        "interchange_station_code": "MAS",
        "interchange_station_name": "MGR Chennai Central",
        "first_train_scheduled_arrival": (now - timedelta(minutes=30)).isoformat(),
        "connecting_scheduled_departure": (now + timedelta(minutes=120)).isoformat(),
        "boarding_cutoff_minutes": 10,
        "platform_transfer_minutes": 12,
        "safety_buffer_minutes": 8,
        "from_platform": "8",
        "to_platform": "3",
        "transfer_source": "platform_matrix",
        "data_captured_at": (now - timedelta(minutes=1)).isoformat(),
        "data_source": "manual",
        "provider_confidence": 0.9,
    }

    safe = api.post(
        "/api/v1/connections/analyze",
        json={**base, "first_train_estimated_arrival": (now - timedelta(minutes=15)).isoformat()},
    )
    assert safe.status_code == 200, safe.text
    assert safe.json()["risk_level"] == "safe"

    caution_payload = {
        **base,
        "connecting_scheduled_departure": (now + timedelta(minutes=50)).isoformat(),
        "first_train_estimated_arrival": (now + timedelta(minutes=10)).isoformat(),
    }
    caution = api.post("/api/v1/connections/analyze", json=caution_payload)
    assert caution.status_code == 200
    assert caution.json()["risk_level"] == "caution"

    missed = api.post(
        "/api/v1/connections/analyze",
        json={
            **caution_payload,
            "first_train_estimated_arrival": (now + timedelta(minutes=45)).isoformat(),
        },
    )
    assert missed.status_code == 200
    assert missed.json()["risk_level"] == "missed"

    unknown = api.post(
        "/api/v1/connections/analyze",
        json={
            **base,
            "first_train_estimated_arrival": (now - timedelta(minutes=15)).isoformat(),
            "platform_transfer_minutes": None,
            "transfer_source": "unknown_station",
        },
    )
    assert unknown.status_code == 200
    assert unknown.json()["risk_level"] == "unknown"

    stale = api.post(
        "/api/v1/connections/analyze",
        json={
            **base,
            "first_train_estimated_arrival": (now - timedelta(minutes=15)).isoformat(),
            "data_captured_at": (now - timedelta(hours=2)).isoformat(),
        },
    )
    assert stale.status_code == 200
    assert stale.json()["risk_level"] == "unknown"
    assert stale.json()["is_data_stale"] is True


def test_journey_crud(api):
    journey = _create_journey(api, days_ahead=20, name="Pytest CRUD journey")
    journey_id = journey["id"]
    assert journey["leg_count"] == 2
    assert journey["connection_count"] == 1
    assert journey["worst_risk"] == "safe"
    assert journey["legs"][0]["data_source"] == "simulated"

    detail = api.get(f"/api/v1/journeys/{journey_id}")
    assert detail.status_code == 200
    assert detail.json()["connections"]

    update = api.put(f"/api/v1/journeys/{journey_id}", json={"name": "Renamed pytest journey"})
    assert update.status_code == 200
    assert update.json()["name"] == "Renamed pytest journey"

    delete = api.delete(f"/api/v1/journeys/{journey_id}")
    assert delete.status_code == 204
    assert api.get(f"/api/v1/journeys/{journey_id}").status_code == 404


def test_demo_lab_reports_expected_verdicts(api):
    response = api.get("/api/v1/simulation/demo")
    assert response.status_code == 200
    body = response.json()
    scenarios = {item["scenario"]: item for item in body["scenarios"]}
    assert set(scenarios) == {"A", "B", "C", "D"}
    for letter, scenario in scenarios.items():
        assert scenario["current_risk"] == scenario["expected_risk"], letter


def test_simulation_workflow_and_alert_deduplication(api):
    journey = _create_journey(api, days_ahead=21, name="Pytest simulation journey")
    journey_id = journey["id"]

    first = api.post(
        f"/api/v1/simulation/journeys/{journey_id}/delay",
        json={"delay_minutes": 45, "confidence": 0.9, "note": "pytest delay"},
    )
    assert first.status_code == 200, first.text
    body = first.json()
    assert body["journey"]["worst_risk"] == "caution"
    assert body["notifications_created"]
    titles = {notification["title"] for notification in body["notifications_created"]}
    assert any("delayed" in title.lower() for title in titles)

    duplicate = api.post(
        f"/api/v1/simulation/journeys/{journey_id}/delay",
        json={"delay_minutes": 45, "confidence": 0.9},
    )
    assert duplicate.status_code == 200
    assert duplicate.json()["notifications_created"] == []

    missed = api.post(
        f"/api/v1/simulation/journeys/{journey_id}/scenario",
        json={"scenario": "D"},
    )
    assert missed.status_code == 200
    missed_body = missed.json()
    assert missed_body["journey"]["worst_risk"] == "missed"
    connection = missed_body["journey"]["connections"][0]
    assert connection["risk_level"] == "missed"
    assert connection["alternatives"]

    stale = api.post(
        f"/api/v1/simulation/journeys/{journey_id}/delay",
        json={
            "delay_minutes": 45,
            "captured_at": (datetime.now(UTC) - timedelta(hours=2)).isoformat(),
        },
    )
    assert stale.status_code == 200
    assert stale.json()["journey"]["worst_risk"] == "unknown"
    assert stale.json()["journey"]["connections"][0]["is_data_stale"] is True

    reset = api.post(f"/api/v1/simulation/journeys/{journey_id}/reset")
    assert reset.status_code == 200
    assert reset.json()["journey"]["worst_risk"] == "safe"
    assert api.delete(f"/api/v1/journeys/{journey_id}").status_code == 204


def test_journey_validation_errors(api):
    invalid_connection = api.post(
        "/api/v1/journeys",
        json={
            "name": "Invalid connection",
            "travel_date": (date.today() + timedelta(days=2)).isoformat(),
            "legs": [
                {
                    "train_number": "FM1001",
                    "from_station_code": "SBC",
                    "to_station_code": "MAS",
                },
                {
                    "train_number": "FM2001",
                    "from_station_code": "BZA",
                    "to_station_code": "MAS",
                },
            ],
        },
    )
    assert invalid_connection.status_code == 422
    assert invalid_connection.json()["error"]["code"] == "validation_error"

    unknown_station = api.post(
        "/api/v1/journeys",
        json={
            "name": "Unknown station",
            "travel_date": (date.today() + timedelta(days=2)).isoformat(),
            "legs": [
                {
                    "train_number": "FM1001",
                    "from_station_code": "ZZZ",
                    "to_station_code": "MAS",
                }
            ],
        },
    )
    assert unknown_station.status_code == 404
    assert unknown_station.json()["error"]["code"] == "station_not_found"

    past_date = api.post(
        "/api/v1/journeys",
        json={
            "name": "Past journey",
            "travel_date": (date.today() - timedelta(days=2)).isoformat(),
            "legs": [
                {
                    "train_number": "FM1001",
                    "from_station_code": "SBC",
                    "to_station_code": "MAS",
                }
            ],
        },
    )
    assert past_date.status_code == 422
    assert past_date.json()["error"]["code"] == "travel_date_in_past"

    assert api.get(f"/api/v1/journeys/{uuid.uuid4()}").status_code == 404


def test_notifications_list_and_mark_read(api):
    listing = api.get("/api/v1/notifications")
    assert listing.status_code == 200
    body = listing.json()
    assert body["items"]
    mark_all = api.patch("/api/v1/notifications/read-all")
    assert mark_all.status_code == 200
    assert mark_all.json()["unread"] == 0
    notification_id = body["items"][0]["id"]
    read = api.patch(f"/api/v1/notifications/{notification_id}/read")
    assert read.status_code == 200
    assert read.json()["already_read"] is True
    assert api.patch(f"/api/v1/notifications/{uuid.uuid4()}/read").status_code == 404


def test_settings_get_and_update(api):
    original = api.get("/api/v1/settings")
    assert original.status_code == 200
    body = original.json()
    assert body["is_demo"] is True
    update = api.put(
        "/api/v1/settings",
        json={"safety_buffer_minutes": 10, "email_notifications": False},
    )
    assert update.status_code == 200
    assert update.json()["safety_buffer_minutes"] == 10
    assert update.json()["email_notifications"] is False
    restore = api.put(
        "/api/v1/settings",
        json={
            "safety_buffer_minutes": body["safety_buffer_minutes"],
            "email_notifications": body["email_notifications"],
        },
    )
    assert restore.status_code == 200


def test_settings_rejects_explicit_null_with_422(api):
    response = api.put("/api/v1/settings", json={"full_name": None})
    assert response.status_code == 422, response.text
    assert response.json()["error"]["code"] == "validation_error"

    for field in ("email_notifications", "safety_buffer_minutes"):
        response = api.put("/api/v1/settings", json={field: None})
        assert response.status_code == 422, (field, response.text)
        assert response.json()["error"]["code"] == "validation_error"


def test_dashboard_next_departure_is_in_the_future(api):
    response = api.get("/api/v1/dashboard/summary")
    assert response.status_code == 200
    body = response.json()
    next_departure = body["next_departure"]
    if next_departure is not None:
        departure = datetime.fromisoformat(next_departure["departure"])
        assert departure > datetime.now(UTC)


def test_simulation_rejects_future_timestamp_and_bad_stop_delays(api):
    journey = _create_journey(api, days_ahead=24, name="Pytest simulation validation")
    journey_id = journey["id"]
    try:
        future = (datetime.now(UTC) + timedelta(hours=1)).isoformat()
        response = api.post(
            f"/api/v1/simulation/journeys/{journey_id}/delay",
            json={"delay_minutes": 10, "captured_at": future},
        )
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "validation_error"

        response = api.post(
            f"/api/v1/simulation/journeys/{journey_id}/delay",
            json={"delay_minutes": 10, "stop_delays": {"MAS": -5}},
        )
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "validation_error"
    finally:
        api.delete(f"/api/v1/journeys/{journey_id}")


def test_notification_lifecycle_allows_reentered_states(api, db):
    from sqlalchemy import func, select

    from app.models import Notification

    journey = _create_journey(api, days_ahead=25, name="Pytest notification lifecycle")
    journey_id = journey["id"]
    journey_uuid = uuid.UUID(journey_id)

    def count(notification_type: str) -> int:
        return (
            db.scalar(
                select(func.count(Notification.id)).where(
                    Notification.journey_id == journey_uuid,
                    Notification.type == notification_type,
                )
            )
            or 0
        )

    try:
        first = api.post(
            f"/api/v1/simulation/journeys/{journey_id}/delay",
            json={"delay_minutes": 45},
        )
        assert first.status_code == 200, first.text
        assert count("risk_change") == 1

        duplicate = api.post(
            f"/api/v1/simulation/journeys/{journey_id}/delay",
            json={"delay_minutes": 45},
        )
        assert duplicate.status_code == 200
        assert count("risk_change") == 1

        reset = api.post(f"/api/v1/simulation/journeys/{journey_id}/reset")
        assert reset.status_code == 200
        assert reset.json()["journey"]["worst_risk"] == "safe"

        reentered = api.post(
            f"/api/v1/simulation/journeys/{journey_id}/delay",
            json={"delay_minutes": 45},
        )
        assert reentered.status_code == 200
        assert reentered.json()["journey"]["worst_risk"] == "caution"
        assert count("risk_change") == 2

        stale_time = datetime.now(UTC) - timedelta(hours=2)
        stale = api.post(
            f"/api/v1/simulation/journeys/{journey_id}/delay",
            json={"delay_minutes": 45, "captured_at": stale_time.isoformat()},
        )
        assert stale.status_code == 200
        assert count("stale_data") == 1

        # Re-applying the same stale observation must not duplicate the alert.
        stale_repeat = api.post(
            f"/api/v1/simulation/journeys/{journey_id}/delay",
            json={"delay_minutes": 45, "captured_at": stale_time.isoformat()},
        )
        assert stale_repeat.status_code == 200
        assert count("stale_data") == 1

        fresh = api.post(
            f"/api/v1/simulation/journeys/{journey_id}/delay",
            json={"delay_minutes": 45},
        )
        assert fresh.status_code == 200
        assert fresh.json()["journey"]["worst_risk"] == "caution"

        stale_again = api.post(
            f"/api/v1/simulation/journeys/{journey_id}/delay",
            json={
                "delay_minutes": 45,
                "captured_at": (datetime.now(UTC) - timedelta(hours=3)).isoformat(),
            },
        )
        assert stale_again.status_code == 200
        assert count("stale_data") == 2
    finally:
        db.rollback()
        api.delete(f"/api/v1/journeys/{journey_id}")
        db.expire_all()


def test_simulation_disabled_in_production(api, db, monkeypatch):
    from app.api.v1 import simulation
    from app.core.security import create_access_token
    from app.services.journeys import ensure_demo_user

    demo_user = ensure_demo_user(db)
    monkeypatch.setattr(
        simulation.settings, "auth_secret_key", "test-production-jwt-secret-key-32bytes"
    )
    monkeypatch.setattr(simulation.settings, "app_env", "production")

    scenarios = api.get("/api/v1/simulation/scenarios")
    assert scenarios.status_code == 200

    token = create_access_token(user_id=str(demo_user.id), role=demo_user.role)
    headers = {"Authorization": f"Bearer {token}"}
    demo = api.get("/api/v1/simulation/demo", headers=headers)
    assert demo.status_code == 200

    unauthenticated_demo = api.get("/api/v1/simulation/demo")
    assert unauthenticated_demo.status_code == 401

    response = api.post("/api/v1/simulation/refresh", headers=headers)
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "simulation_disabled"


def test_demo_user_cannot_access_another_users_data(api, db):
    from sqlalchemy import delete, func, select

    from app.models import ConnectionAnalysis, Journey, Notification, User
    from app.schemas.journey import JourneyCreate, JourneyLegCreate
    from app.services.journeys import create_journey
    from app.services.train_data.service import today_in_timezone

    email = f"isolation-{uuid.uuid4().hex[:8]}@example.com"
    other = User(
        email=email,
        full_name="Other User",
        is_demo=False,
        safety_buffer_minutes=8,
    )
    db.add(other)
    db.commit()
    db.refresh(other)
    try:
        other_journey, _ = create_journey(
            db,
            other,
            JourneyCreate(
                name="Other user private journey",
                travel_date=today_in_timezone() + timedelta(days=12),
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
            ),
        )
        other_journey_id = other_journey.id
        analysis_count = db.scalar(
            select(func.count(ConnectionAnalysis.id)).where(
                ConnectionAnalysis.journey_id == other_journey_id
            )
        )
        other_notification_id = db.scalar(
            select(Notification.id).where(Notification.user_id == other.id).limit(1)
        )
        assert analysis_count == 1
        assert other_notification_id is not None

        assert api.get(f"/api/v1/journeys/{other_journey_id}").status_code == 404
        assert (
            api.put(f"/api/v1/journeys/{other_journey_id}", json={"name": "Hijacked"}).status_code
            == 404
        )
        assert api.delete(f"/api/v1/journeys/{other_journey_id}").status_code == 404
        assert api.post(f"/api/v1/journeys/{other_journey_id}/refresh").status_code == 404
        assert api.get(f"/api/v1/journeys/{other_journey_id}/risk").status_code == 404
        assert api.get(f"/api/v1/journeys/{other_journey_id}/alternatives").status_code == 404
        assert (
            api.post(
                f"/api/v1/simulation/journeys/{other_journey_id}/scenario",
                json={"scenario": "B"},
            ).status_code
            == 404
        )
        assert (
            api.post(
                f"/api/v1/simulation/journeys/{other_journey_id}/delay",
                json={"delay_minutes": 45},
            ).status_code
            == 404
        )
        assert api.post(f"/api/v1/simulation/journeys/{other_journey_id}/reset").status_code == 404

        listing = api.get("/api/v1/journeys", params={"limit": 100})
        assert all(item["id"] != str(other_journey_id) for item in listing.json()["items"])

        notifications = api.get("/api/v1/notifications", params={"limit": 200}).json()
        assert all(item["id"] != str(other_notification_id) for item in notifications["items"])
        assert api.patch(f"/api/v1/notifications/{other_notification_id}/read").status_code == 404

        refreshed = api.post("/api/v1/simulation/refresh")
        assert refreshed.status_code == 200
        db.expire_all()
        assert (
            db.scalar(
                select(func.count(ConnectionAnalysis.id)).where(
                    ConnectionAnalysis.journey_id == other_journey_id
                )
            )
            == analysis_count
        )

        settings = api.put("/api/v1/settings", json={"full_name": "Demo Passenger"})
        assert settings.status_code == 200
        db.expire_all()
        assert db.get(User, other.id).full_name == "Other User"
    finally:
        db.rollback()
        db.execute(delete(Journey).where(Journey.user_id == other.id))
        db.execute(delete(Notification).where(Notification.user_id == other.id))
        db.execute(delete(User).where(User.id == other.id))
        db.commit()


def test_cors_allows_only_configured_origins(api):
    allowed = api.options(
        "/api/v1/health",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert allowed.headers.get("access-control-allow-origin") == "http://localhost:3000"

    blocked = api.options(
        "/api/v1/health",
        headers={
            "Origin": "https://attacker.example",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert "access-control-allow-origin" not in blocked.headers


def test_connection_preview_includes_walk_boarding_and_passenger_buffer(api):
    params = {"source": "MAS", "destination": "BZA", "date": date.today().isoformat()}
    safety = api.get("/api/v1/settings").json()["safety_buffer_minutes"]
    for platform, source in [("8", "platform_matrix"), (None, "station_default_unknown_platform")]:
        response = api.get(
            "/api/v1/trains/connections", params={**params, "incoming_platform": platform or ""}
        )
        assert response.status_code == 200
        transfer = next(
            item["transfer"]
            for item in response.json()["items"]
            if item["train_number"] == "FM2001"
        )
        assert transfer["source"] == source
        assert transfer["safety"] == safety
        assert transfer["walk"] > 0
        assert transfer["required"] == transfer["walk"] + safety + 10
