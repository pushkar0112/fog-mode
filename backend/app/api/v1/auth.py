"""Authentication endpoints: register, login, refresh, logout, and current user."""

from __future__ import annotations

from fastapi import APIRouter, Request, Response, status

from app.api.deps import CurrentUser, DbSession
from app.core.config import settings
from app.core.errors import AppError
from app.core.security import (
    ACCESS_COOKIE_NAME,
    CSRF_COOKIE_NAME,
    REFRESH_COOKIE_NAME,
    generate_csrf_token,
)
from app.schemas.auth import (
    AuthSessionOut,
    AuthUserOut,
    LoginRequest,
    RefreshRequest,
    RegisterRequest,
)
from app.services.auth import (
    authenticate_user,
    issue_session_tokens,
    register_user,
    revoke_refresh_token,
    rotate_refresh_token,
)

router = APIRouter(prefix="/auth", tags=["auth"])


def _set_auth_cookies(response: Response, access_token: str, refresh_token: str) -> None:
    secure = settings.auth_cookie_secure or settings.app_env.lower() == "production"
    response.set_cookie(
        key=ACCESS_COOKIE_NAME,
        value=access_token,
        httponly=True,
        samesite="lax",
        secure=secure,
        max_age=max(60, settings.auth_access_token_minutes * 60),
        path="/",
    )
    response.set_cookie(
        key=REFRESH_COOKIE_NAME,
        value=refresh_token,
        httponly=True,
        samesite="lax",
        secure=secure,
        max_age=max(3600, settings.auth_refresh_token_days * 86400),
        path="/api/v1/auth",
    )
    response.set_cookie(
        key=CSRF_COOKIE_NAME,
        value=generate_csrf_token(),
        httponly=False,
        samesite="lax",
        secure=secure,
        max_age=max(3600, settings.auth_refresh_token_days * 86400),
        path="/",
    )


def _clear_auth_cookies(response: Response) -> None:
    response.delete_cookie(key=ACCESS_COOKIE_NAME, path="/")
    response.delete_cookie(key=REFRESH_COOKIE_NAME, path="/api/v1/auth")
    response.delete_cookie(key=CSRF_COOKIE_NAME, path="/")


@router.post("/register", response_model=AuthSessionOut, status_code=status.HTTP_201_CREATED)
def register(db: DbSession, payload: RegisterRequest, response: Response) -> dict:
    user = register_user(
        db,
        email=payload.email,
        full_name=payload.full_name,
        password=payload.password,
    )
    access_token, refresh_token = issue_session_tokens(db, user)
    _set_auth_cookies(response, access_token, refresh_token)
    return {
        "user": AuthUserOut.model_validate(user),
        "access_token": access_token,
        "token_type": "bearer",
        "expires_in": settings.auth_access_token_minutes * 60,
    }


@router.post("/login", response_model=AuthSessionOut)
def login(db: DbSession, payload: LoginRequest, response: Response) -> dict:
    user = authenticate_user(db, email=payload.email, password=payload.password)
    access_token, refresh_token = issue_session_tokens(db, user)
    _set_auth_cookies(response, access_token, refresh_token)
    return {
        "user": AuthUserOut.model_validate(user),
        "access_token": access_token,
        "token_type": "bearer",
        "expires_in": settings.auth_access_token_minutes * 60,
    }


@router.post("/refresh", response_model=AuthSessionOut)
def refresh(
    request: Request,
    db: DbSession,
    response: Response,
    payload: RefreshRequest | None = None,
) -> dict:
    raw_token = (
        payload.refresh_token
        if payload and payload.refresh_token
        else request.cookies.get(REFRESH_COOKIE_NAME)
    )
    if not raw_token:
        raise AppError(
            "Refresh token is required.",
            status_code=401,
            code="missing_refresh_token",
        )
    user, access_token, new_refresh = rotate_refresh_token(db, raw_token)
    _set_auth_cookies(response, access_token, new_refresh)
    return {
        "user": AuthUserOut.model_validate(user),
        "access_token": access_token,
        "token_type": "bearer",
        "expires_in": settings.auth_access_token_minutes * 60,
    }


@router.post("/logout")
def logout(
    request: Request,
    db: DbSession,
    response: Response,
    payload: RefreshRequest | None = None,
) -> dict:
    raw_token = (
        payload.refresh_token
        if payload and payload.refresh_token
        else request.cookies.get(REFRESH_COOKIE_NAME)
    )
    revoke_refresh_token(db, raw_token)
    _clear_auth_cookies(response)
    return {"status": "logged_out"}


@router.get("/me", response_model=AuthUserOut)
def me(user: CurrentUser) -> AuthUserOut:
    return AuthUserOut.model_validate(user)
