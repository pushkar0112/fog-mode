"""Authentication, refresh-token rotation, and revocation service."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.constants import UserRole
from app.core.errors import AppError
from app.core.security import (
    create_access_token,
    generate_refresh_token,
    hash_password,
    hash_refresh_token,
    verify_password,
)
from app.models import RefreshToken, User


def register_user(
    db: Session,
    *,
    email: str,
    full_name: str,
    password: str,
) -> User:
    existing = db.scalar(select(User).where(User.email == email))
    if existing is not None:
        raise AppError(
            "An account with this email already exists.",
            status_code=409,
            code="email_already_registered",
        )
    user = User(
        email=email,
        full_name=full_name,
        password_hash=hash_password(password),
        role=UserRole.PASSENGER.value,
        is_demo=False,
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def authenticate_user(db: Session, *, email: str, password: str) -> User:
    user = db.scalar(select(User).where(User.email == email))
    valid = verify_password(password, user.password_hash if user else None)
    if user is None or not valid or not user.is_active:
        raise AppError(
            "Invalid email or password.",
            status_code=401,
            code="invalid_credentials",
        )
    return user


def issue_session_tokens(
    db: Session,
    user: User,
    *,
    family_id: uuid.UUID | None = None,
    now: datetime | None = None,
) -> tuple[str, str]:
    now = now or datetime.now(UTC)
    raw_refresh = generate_refresh_token()
    refresh_row = RefreshToken(
        id=uuid.uuid4(),
        user_id=user.id,
        token_hash=hash_refresh_token(raw_refresh),
        family_id=family_id or uuid.uuid4(),
        expires_at=now + timedelta(days=max(1, settings.auth_refresh_token_days)),
        created_at=now,
    )
    db.add(refresh_row)
    db.commit()
    access = create_access_token(user_id=str(user.id), role=user.role, now=now)
    return access, raw_refresh


def rotate_refresh_token(
    db: Session, raw_refresh_token: str, *, now: datetime | None = None
) -> tuple[User, str, str]:
    now = now or datetime.now(UTC)
    token_hash = hash_refresh_token(raw_refresh_token)
    existing = db.scalar(
        select(RefreshToken).where(RefreshToken.token_hash == token_hash).with_for_update()
    )
    if existing is None:
        raise AppError(
            "Invalid or expired refresh token.",
            status_code=401,
            code="invalid_refresh_token",
        )
    if existing.revoked_at is not None:
        # Refresh token reuse detected: revoke entire token family.
        db.execute(
            update(RefreshToken)
            .where(
                RefreshToken.family_id == existing.family_id,
                RefreshToken.revoked_at.is_(None),
            )
            .values(revoked_at=now)
        )
        db.commit()
        raise AppError(
            "Refresh token has been revoked.",
            status_code=401,
            code="refresh_token_reused",
        )
    if existing.expires_at <= now:
        existing.revoked_at = now
        db.commit()
        raise AppError(
            "Refresh token has expired.",
            status_code=401,
            code="refresh_token_expired",
        )
    user = db.get(User, existing.user_id)
    if user is None or not user.is_active:
        raise AppError("Account is inactive.", status_code=401, code="account_inactive")

    new_raw_refresh = generate_refresh_token()
    new_row = RefreshToken(
        id=uuid.uuid4(),
        user_id=user.id,
        token_hash=hash_refresh_token(new_raw_refresh),
        family_id=existing.family_id,
        expires_at=now + timedelta(days=max(1, settings.auth_refresh_token_days)),
        created_at=now,
    )
    existing.revoked_at = now
    existing.replaced_by_id = new_row.id
    db.add(new_row)
    db.commit()
    new_access = create_access_token(user_id=str(user.id), role=user.role, now=now)
    return user, new_access, new_raw_refresh


def revoke_refresh_token(
    db: Session, raw_refresh_token: str | None, *, now: datetime | None = None
) -> None:
    if not raw_refresh_token:
        return
    now = now or datetime.now(UTC)
    token_hash = hash_refresh_token(raw_refresh_token)
    existing = db.scalar(
        select(RefreshToken).where(RefreshToken.token_hash == token_hash).with_for_update()
    )
    if existing is not None and existing.revoked_at is None:
        existing.revoked_at = now
        db.commit()
