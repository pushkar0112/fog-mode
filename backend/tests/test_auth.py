"""Security tests for registration, JWT/refresh rotation, RBAC, IDOR, and rate limiting."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.constants import UserRole
from app.core.security import create_access_token
from app.db.seed import today_ist
from app.main import app
from app.models import User


def _register(client: TestClient, email: str, name: str, password: str = "StrongPass123!"):
    return client.post(
        "/api/v1/auth/register",
        json={"email": email, "full_name": name, "password": password},
    )


def test_registration_duplicate_email_and_no_password_hash_exposure(db):
    with TestClient(app) as c:
        res = _register(c, "alice.auth@example.com", "Alice Passenger")
        assert res.status_code == 201, res.text
        body = res.json()
        assert body["user"]["email"] == "alice.auth@example.com"
        assert body["user"]["role"] == UserRole.PASSENGER.value
        assert "password_hash" not in json.dumps(body)
        assert "StrongPass123!" not in json.dumps(body)

        dup = _register(c, "alice.auth@example.com", "Alice Duplicate")
        assert dup.status_code == 409
        assert dup.json()["error"]["code"] == "email_already_registered"


def test_login_generic_errors_expired_token_rotation_and_logout(db, monkeypatch):
    monkeypatch.setattr(settings, "auth_allow_demo_fallback", False)

    with TestClient(app) as c:
        _register(c, "bob.auth@example.com", "Bob Passenger")

        # Unknown email and wrong password return identical generic error.
        bad_email = c.post(
            "/api/v1/auth/login",
            json={"email": "nobody@example.com", "password": "StrongPass123!"},
        )
        bad_pass = c.post(
            "/api/v1/auth/login",
            json={"email": "bob.auth@example.com", "password": "WrongPassword!"},
        )
        assert bad_email.status_code == 401
        assert bad_pass.status_code == 401
        assert bad_email.json()["error"]["message"] == bad_pass.json()["error"]["message"]

        # Valid login sets HttpOnly cookies and allows /auth/me.
        ok = c.post(
            "/api/v1/auth/login",
            json={"email": "bob.auth@example.com", "password": "StrongPass123!"},
        )
        assert ok.status_code == 200
        old_refresh = c.cookies.get("fogmode_refresh_token")
        assert old_refresh

        me = c.get("/api/v1/auth/me")
        assert me.status_code == 200
        assert me.json()["email"] == "bob.auth@example.com"

        # Refresh token rotation issues new token and revokes old one.
        csrf_token = c.cookies.get("fogmode_csrf_token") or ""
        refreshed = c.post("/api/v1/auth/refresh", headers={"X-CSRF-Token": csrf_token})
        assert refreshed.status_code == 200
        new_refresh = c.cookies.get("fogmode_refresh_token")
        new_csrf = c.cookies.get("fogmode_csrf_token") or ""
        assert new_refresh and new_refresh != old_refresh

        # Replaying the rotated old refresh token triggers reuse detection (401) & revokes family.
        reused = c.post(
            "/api/v1/auth/refresh",
            json={"refresh_token": old_refresh},
            headers={"X-CSRF-Token": new_csrf},
        )
        assert reused.status_code == 401
        assert reused.json()["error"]["code"] == "refresh_token_reused"

        # Family was revoked, so even new_refresh is now invalid until re-login.
        after_reuse = c.post(
            "/api/v1/auth/refresh",
            json={"refresh_token": new_refresh},
            headers={"X-CSRF-Token": new_csrf},
        )
        assert after_reuse.status_code == 401

        # Re-login then logout revokes the refresh token.
        c.post(
            "/api/v1/auth/login",
            json={"email": "bob.auth@example.com", "password": "StrongPass123!"},
        )
        active_refresh = c.cookies.get("fogmode_refresh_token")
        active_csrf = c.cookies.get("fogmode_csrf_token") or ""
        out = c.post("/api/v1/auth/logout", headers={"X-CSRF-Token": active_csrf})
        assert out.status_code == 200
        revoked = c.post("/api/v1/auth/refresh", json={"refresh_token": active_refresh})
        assert revoked.status_code == 401

        # Missing & malformed & expired access tokens fail with 401.
        c.cookies.clear()
        assert c.get("/api/v1/auth/me").status_code == 401
        assert (
            c.get("/api/v1/auth/me", headers={"Authorization": "InvalidHeader"}).status_code == 401
        )
        expired_token = create_access_token(
            user_id=ok.json()["user"]["id"],
            role="passenger",
            now=datetime.now(UTC) - timedelta(hours=2),
        )
        expired_res = c.get(
            "/api/v1/auth/me", headers={"Authorization": f"Bearer {expired_token}"}
        )
        assert expired_res.status_code == 401


def test_passenger_isolation_and_rbac_admin_enforcement(db, monkeypatch):
    monkeypatch.setattr(settings, "auth_allow_demo_fallback", False)

    with TestClient(app) as client_a, TestClient(app) as client_b, TestClient(app) as admin_client:
        reg_a = _register(client_a, "p1.rbac@example.com", "Passenger One")
        reg_b = _register(client_b, "p2.rbac@example.com", "Passenger Two")
        reg_admin = _register(admin_client, "admin.rbac@example.com", "Admin User")
        assert reg_a.status_code == 201
        assert reg_b.status_code == 201
        assert reg_admin.status_code == 201

        # Promote admin user in DB and re-login so JWT carries admin role.
        admin_row = db.get(User, reg_admin.json()["user"]["id"])
        assert admin_row is not None
        admin_row.role = UserRole.ADMIN.value
        db.commit()
        admin_client.post(
            "/api/v1/auth/login",
            json={"email": "admin.rbac@example.com", "password": "StrongPass123!"},
        )

        csrf_a = client_a.cookies.get("fogmode_csrf_token") or ""
        csrf_b = client_b.cookies.get("fogmode_csrf_token") or ""
        csrf_admin = admin_client.cookies.get("fogmode_csrf_token") or ""

        # Passenger A creates a journey.
        travel_date = (today_ist() + timedelta(days=3)).isoformat()
        created = client_a.post(
            "/api/v1/journeys",
            json={
                "name": "Passenger A Trip",
                "travel_date": travel_date,
                "legs": [
                    {"train_number": "FM1001", "from_station_code": "SBC", "to_station_code": "MAS"}
                ],
            },
            headers={"X-CSRF-Token": csrf_a},
        )
        assert created.status_code == 201
        jid = created.json()["journey"]["id"]

        # Passenger B cannot read, monitor, or delete Passenger A's journey.
        assert client_b.get(f"/api/v1/journeys/{jid}").status_code == 404
        assert (
            client_b.post(
                f"/api/v1/journeys/{jid}/monitoring/activate",
                headers={"X-CSRF-Token": csrf_b},
            ).status_code
            == 404
        )
        assert (
            client_b.delete(
                f"/api/v1/journeys/{jid}",
                headers={"X-CSRF-Token": csrf_b},
            ).status_code
            == 404
        )

        # Passenger B does not see Passenger A's notifications.
        notifs_b = client_b.get("/api/v1/notifications").json()
        assert all(n["journey_id"] != jid for n in notifs_b["items"])

        # Passengers cannot access admin-only endpoints (403); admin succeeds (200).
        assert client_a.get("/api/v1/admin/monitoring").status_code == 403
        assert (
            client_a.post(
                "/api/v1/admin/monitoring/run",
                headers={"X-CSRF-Token": csrf_a},
            ).status_code
            == 403
        )
        assert client_a.get("/api/v1/admin/users").status_code == 403

        assert admin_client.get("/api/v1/admin/monitoring").status_code == 200
        assert (
            admin_client.post(
                "/api/v1/admin/monitoring/run",
                headers={"X-CSRF-Token": csrf_admin},
            ).status_code
            == 200
        )
        users_res = admin_client.get("/api/v1/admin/users")
        assert users_res.status_code == 200
        assert "password_hash" not in json.dumps(users_res.json())


def test_distributed_rate_limiting_enforces_auth_limit(monkeypatch):
    # Temporarily lower auth middleware limit on the live app middleware stack.
    rate_mw = None
    mw = app.middleware_stack
    while mw is not None:
        if mw.__class__.__name__ == "RateLimitMiddleware":
            rate_mw = mw
            break
        mw = getattr(mw, "app", None)
    assert rate_mw is not None
    original_auth_limit = rate_mw.auth_limit
    rate_mw.auth_limit = 3
    try:
        with TestClient(app) as c:
            statuses = [
                c.post(
                    "/api/v1/auth/login",
                    json={"email": "missing@example.com", "password": "bad"},
                ).status_code
                for _ in range(4)
            ]
        assert statuses[:3] == [401, 401, 401]
        assert statuses[3] == 429
    finally:
        rate_mw.auth_limit = original_auth_limit
