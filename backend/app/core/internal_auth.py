"""HMAC authentication for the internal AWS Lambda integration endpoint."""

from __future__ import annotations

import hashlib
import hmac
import time
from collections.abc import Mapping

from app.core.config import settings
from app.core.errors import AppError

TIMESTAMP_HEADER = "x-fogmode-timestamp"
SIGNATURE_HEADER = "x-fogmode-signature"
EVENT_ID_HEADER = "x-fogmode-event-id"
REQUEST_ID_HEADER = "x-fogmode-request-id"


def build_internal_signature(secret: str, timestamp: str, event_id: str, body: bytes) -> str:
    """Return the canonical HMAC-SHA256 signature for an internal request."""
    message = f"{timestamp}\n{event_id}\n".encode() + body
    return hmac.new(secret.encode("utf-8"), message, hashlib.sha256).hexdigest()


def verify_internal_signature(
    headers: Mapping[str, str],
    body: bytes,
    *,
    now_epoch: float | None = None,
) -> tuple[str, str | None]:
    """Validate headers, timestamp freshness, and HMAC; return event and request IDs."""
    secret = (settings.internal_hmac_secret or "").strip()
    if len(secret) < 32:
        raise AppError(
            "Internal monitoring authentication is not configured.",
            status_code=503,
            code="internal_auth_not_configured",
        )

    event_id = (headers.get(EVENT_ID_HEADER) or "").strip()
    timestamp = (headers.get(TIMESTAMP_HEADER) or "").strip()
    provided = (headers.get(SIGNATURE_HEADER) or "").strip().lower()
    if not event_id or not timestamp or not provided:
        raise AppError(
            "Internal authentication headers are required.",
            status_code=401,
            code="internal_auth_required",
        )
    if len(event_id) > 128:
        raise AppError(
            "Internal event identifier is invalid.",
            status_code=401,
            code="internal_event_invalid",
        )
    try:
        timestamp_value = int(timestamp)
    except ValueError as exc:
        raise AppError(
            "Internal request timestamp is invalid.",
            status_code=401,
            code="internal_timestamp_invalid",
        ) from exc

    current = time.time() if now_epoch is None else now_epoch
    max_skew = max(1, int(settings.internal_hmac_max_skew_seconds))
    if abs(current - timestamp_value) > max_skew:
        raise AppError(
            "Internal request timestamp is outside the allowed window.",
            status_code=401,
            code="internal_timestamp_invalid",
        )

    expected = build_internal_signature(secret, timestamp, event_id, body)
    if not hmac.compare_digest(expected, provided):
        raise AppError(
            "Internal request signature is invalid.",
            status_code=401,
            code="internal_signature_invalid",
        )

    request_id = (headers.get(REQUEST_ID_HEADER) or "").strip()[:128] or None
    return event_id, request_id
