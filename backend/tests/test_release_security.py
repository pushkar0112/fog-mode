"""Phase 7 release-candidate security tests: CSRF, concurrency, admin provisioning, prod gates."""

from __future__ import annotations

import concurrent.futures

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.constants import UserRole
from app.db.bootstrap_admin import bootstrap_admin
from app.main import app


def test_csrf_protects_cookie_authenticated_state_changing_requests():
    with TestClient(app) as c:
        res = c.post(
            "/api/v1/auth/register",
            json={
                "email": "csrf.user@example.com",
                "full_name": "CSRF User",
                "password": "StrongPassword123!",
            },
        )
        assert res.status_code == 201
        csrf_token = c.cookies.get("fogmode_csrf_token")
        assert csrf_token

        # Missing CSRF token -> 403
        missing = c.put("/api/v1/settings", json={"full_name": "Hacked Name"})
        assert missing.status_code == 403
        assert missing.json()["error"]["code"] == "csrf_validation_failed"

        # Invalid CSRF token -> 403
        wrong = c.put(
            "/api/v1/settings",
            json={"full_name": "Hacked Name"},
            headers={"X-CSRF-Token": "wrong-token"},
        )
        assert wrong.status_code == 403
        assert wrong.json()["error"]["code"] == "csrf_validation_failed"

        # Malicious cross-origin Origin header -> 403
        cross_origin = c.put(
            "/api/v1/settings",
            json={"full_name": "Hacked Name"},
            headers={"X-CSRF-Token": csrf_token, "Origin": "https://evil.attacker.example"},
        )
        assert cross_origin.status_code == 403
        assert cross_origin.json()["error"]["code"] == "csrf_origin_rejected"

        # Valid CSRF token + allowed origin -> 200
        ok = c.put(
            "/api/v1/settings",
            json={"full_name": "CSRF Verified User"},
            headers={"X-CSRF-Token": csrf_token, "Origin": "http://localhost:3000"},
        )
        assert ok.status_code == 200
        assert ok.json()["full_name"] == "CSRF Verified User"


def test_registration_rejects_role_manipulation_and_bootstrap_admin_works(db):
    with TestClient(app) as c:
        manipulated = c.post(
            "/api/v1/auth/register",
            json={
                "email": "escalate@example.com",
                "full_name": "Escalation Attempt",
                "password": "StrongPassword123!",
                "role": "admin",
            },
        )
        assert manipulated.status_code == 422

    with pytest.raises(ValueError, match="12 characters"):
        bootstrap_admin(email="adm@example.com", full_name="Admin", password="short")

    admin_user = bootstrap_admin(
        email="ops.admin@example.com",
        full_name="Ops Admin",
        password="VeryStrongAdminPassword123!",
    )
    assert admin_user.role == UserRole.ADMIN.value
    assert admin_user.is_demo is False


def test_concurrent_refresh_requests_allow_only_one_rotation():
    with TestClient(app) as setup_client:
        reg = setup_client.post(
            "/api/v1/auth/register",
            json={
                "email": "concurrent.refresh@example.com",
                "full_name": "Concurrent Refresh",
                "password": "StrongPassword123!",
            },
        )
        assert reg.status_code == 201
        raw_refresh = setup_client.cookies.get("fogmode_refresh_token")
        assert raw_refresh

    def do_refresh() -> int:
        with TestClient(app) as c:
            resp = c.post("/api/v1/auth/refresh", json={"refresh_token": raw_refresh})
            return resp.status_code

    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        statuses = list(pool.map(lambda _: do_refresh(), range(4)))

    assert statuses.count(200) == 1
    assert statuses.count(401) == 3


def test_production_config_validation_fails_safely():
    bad_env = Settings(app_env="invalid_env")
    with pytest.raises(RuntimeError, match="APP_ENV"):
        bad_env.validate_runtime()

    weak_secret = Settings(
        app_env="production",
        auth_secret_key="too-short",
        auth_cookie_secure=True,
        auth_allow_demo_fallback=False,
    )
    with pytest.raises(RuntimeError, match="AUTH_SECRET_KEY"):
        weak_secret.validate_runtime()

    insecure_cookie = Settings(
        app_env="production",
        auth_secret_key="x" * 32,
        auth_cookie_secure=False,
        auth_allow_demo_fallback=False,
    )
    with pytest.raises(RuntimeError, match="AUTH_COOKIE_SECURE"):
        insecure_cookie.validate_runtime()

    demo_enabled = Settings(
        app_env="production",
        auth_secret_key="x" * 32,
        auth_cookie_secure=True,
        auth_allow_demo_fallback=True,
    )
    with pytest.raises(RuntimeError, match="AUTH_ALLOW_DEMO_FALLBACK"):
        demo_enabled.validate_runtime()

    wildcard_cors = Settings(
        app_env="production",
        auth_secret_key="x" * 32,
        auth_cookie_secure=True,
        auth_allow_demo_fallback=False,
        cors_origins="*",
    )
    with pytest.raises(RuntimeError, match="CORS_ORIGINS"):
        wildcard_cors.validate_runtime()

    valid_prod = Settings(
        app_env="production",
        auth_secret_key="x" * 40,
        auth_cookie_secure=True,
        auth_allow_demo_fallback=False,
        cors_origins="https://fogmode.example.com",
    )
    valid_prod.validate_runtime()
