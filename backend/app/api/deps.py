"""FastAPI dependencies."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models import User
from app.services.journeys import ensure_demo_user

DbSession = Annotated[Session, Depends(get_db)]


def get_current_user(db: DbSession) -> User:
    """Resolve the local demonstration user.

    This project intentionally does not implement production authentication.
    There is a single seeded demo passenger, documented in the README. Any
    future auth layer must replace this dependency explicitly.
    """
    return ensure_demo_user(db)


CurrentUser = Annotated[User, Depends(get_current_user)]
