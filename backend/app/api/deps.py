"""FastAPI authentication, RBAC, and database dependencies."""

from __future__ import annotations

import uuid
from typing import Annotated

import jwt
from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.constants import UserRole
from app.core.errors import AppError
from app.core.security import ACCESS_COOKIE_NAME, decode_access_token
from app.db.session import get_db
from app.models import User
from app.services.journeys import ensure_demo_user

DbSession = Annotated[Session, Depends(get_db)]


def _extract_bearer_or_cookie(request: Request) -> str | None:
    auth_header = request.headers.get("authorization")
    if auth_header:
        parts = auth_header.split(" ", 1)
        if len(parts) == 2 and parts[0].lower() == "bearer" and parts[1].strip():
            return parts[1].strip()
        raise AppError(
            "Malformed Authorization header.",
            status_code=401,
            code="malformed_authorization_header",
        )
    cookie_token = request.cookies.get(ACCESS_COOKIE_NAME)
    return cookie_token.strip() if cookie_token and cookie_token.strip() else None


def get_current_user(request: Request, db: DbSession) -> User:
    """Resolve the authenticated user from JWT Bearer/cookie, with dev-only demo fallback."""
    token = _extract_bearer_or_cookie(request)
    if token is None:
        if settings.app_env.lower() == "production" or not settings.auth_allow_demo_fallback:
            raise AppError(
                "Authentication is required.",
                status_code=401,
                code="authentication_required",
            )
        return ensure_demo_user(db)

    try:
        payload = decode_access_token(token)
        user_id = uuid.UUID(str(payload["sub"]))
    except (jwt.PyJWTError, ValueError) as exc:
        raise AppError(
            "Invalid or expired access token.",
            status_code=401,
            code="invalid_access_token",
        ) from exc

    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise AppError(
            "Authenticated user is unavailable.",
            status_code=401,
            code="invalid_access_token",
        )
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def require_roles(*allowed_roles: UserRole):
    """Dependency factory enforcing RBAC role membership."""
    allowed = {role.value for role in allowed_roles}

    def _checker(user: CurrentUser) -> User:
        if user.role not in allowed:
            raise AppError(
                "You do not have permission to perform this action.",
                status_code=403,
                code="forbidden",
            )
        return user

    return _checker


AdminUser = Annotated[User, Depends(require_roles(UserRole.ADMIN))]
