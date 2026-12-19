from __future__ import annotations

from fastapi import APIRouter

from app.api.deps import CurrentUser, DbSession
from app.schemas.companion import (
    CompanionMessageRequest,
    CompanionMetaOut,
    CompanionReplyOut,
)
from app.services.companion.service import companion_meta, handle_message

router = APIRouter(prefix="/companion", tags=["companion"])


@router.get("/meta", response_model=CompanionMetaOut)
def get_meta() -> dict:
    """Describe the active companion provider, languages and limits."""
    return companion_meta()


@router.post("/messages", response_model=CompanionReplyOut)
def send_message(db: DbSession, user: CurrentUser, payload: CompanionMessageRequest) -> dict:
    """Answer a passenger question using only the caller's own journey data."""
    return handle_message(db, user, payload)
