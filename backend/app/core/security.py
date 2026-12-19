"""Password hashing, JWT access tokens, and opaque refresh token helpers."""

from __future__ import annotations

import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
from pwdlib import PasswordHash

from app.core.config import settings

_PASSWORD_HASHER = PasswordHash.recommended()
_EPHEMERAL_DEV_SECRET = secrets.token_urlsafe(48)
_DUMMY_HASH = _PASSWORD_HASHER.hash("fogmode-timing-protection-dummy-secret")

ACCESS_COOKIE_NAME = "fogmode_access_token"
REFRESH_COOKIE_NAME = "fogmode_refresh_token"
CSRF_COOKIE_NAME = "fogmode_csrf_token"


def get_jwt_secret() -> str:
    configured = (settings.auth_secret_key or "").strip()
    if configured:
        return configured
    if settings.app_env.lower() == "production":
        raise RuntimeError("AUTH_SECRET_KEY must be configured when APP_ENV=production.")
    return _EPHEMERAL_DEV_SECRET


def hash_password(password: str) -> str:
    return _PASSWORD_HASHER.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    if not password_hash:
        _PASSWORD_HASHER.verify(password, _DUMMY_HASH)
        return False
    return _PASSWORD_HASHER.verify(password, password_hash)


def create_access_token(*, user_id: str, role: str, now: datetime | None = None) -> str:
    now = now or datetime.now(UTC)
    exp = now + timedelta(minutes=max(1, settings.auth_access_token_minutes))
    payload = {
        "sub": user_id,
        "role": role,
        "type": "access",
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
    }
    return jwt.encode(payload, get_jwt_secret(), algorithm="HS256")


def decode_access_token(token: str) -> dict[str, Any]:
    payload = jwt.decode(token, get_jwt_secret(), algorithms=["HS256"])
    if payload.get("type") != "access" or not payload.get("sub"):
        raise jwt.InvalidTokenError("Invalid access token payload.")
    return payload


def generate_refresh_token() -> str:
    return secrets.token_urlsafe(48)


def hash_refresh_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def generate_csrf_token() -> str:
    return secrets.token_urlsafe(32)
