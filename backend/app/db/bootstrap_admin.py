"""Secure CLI utility to provision or promote an ADMIN account.

Usage:
    python -m app.db.bootstrap_admin --email admin@example.com --name "Admin User"
"""

from __future__ import annotations

import argparse
import getpass
import os

from sqlalchemy import select

from app.core.constants import UserRole
from app.core.security import hash_password
from app.db.session import SessionLocal
from app.models import User


def bootstrap_admin(*, email: str, full_name: str, password: str) -> User:
    cleaned_email = email.strip().lower()
    if len(password) < 12:
        raise ValueError("Admin password must be at least 12 characters.")
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == cleaned_email))
        if user is None:
            user = User(
                email=cleaned_email,
                full_name=full_name.strip(),
                password_hash=hash_password(password),
                role=UserRole.ADMIN.value,
                is_demo=False,
                is_active=True,
            )
            db.add(user)
        else:
            user.full_name = full_name.strip()
            user.password_hash = hash_password(password)
            user.role = UserRole.ADMIN.value
            user.is_demo = False
            user.is_active = True
        db.commit()
        db.refresh(user)
        return user


def main() -> None:
    parser = argparse.ArgumentParser(description="Provision a Fog Mode ADMIN user.")
    parser.add_argument("--email", required=True)
    parser.add_argument("--name", required=True)
    args = parser.parse_args()

    password = os.environ.get("FOGMODE_ADMIN_PASSWORD") or getpass.getpass(
        "Admin password (min 12 chars): "
    )
    user = bootstrap_admin(email=args.email, full_name=args.name, password=password)
    print(f"Provisioned ADMIN user id={user.id} email={user.email}")


if __name__ == "__main__":
    main()
