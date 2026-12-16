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


def test_simulation_disabled_in_production(api, monkeypatch):
    from app.api.v1 import simulation

    monkeypatch.setattr(simulation.settings, "app_env", "production")
    response = api.post("/api/v1/simulation/refresh")
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "simulation_disabled"
