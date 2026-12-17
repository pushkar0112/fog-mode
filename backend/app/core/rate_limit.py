"""Distributed PostgreSQL-backed rate limiting with separate auth and API limits."""

from __future__ import annotations

import logging
from datetime import UTC, datetime

from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import SQLAlchemyError
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

from app.db.session import SessionLocal
from app.models import RateLimitBucket

logger = logging.getLogger(__name__)


class RateLimitMiddleware(BaseHTTPMiddleware):
    def __init__(
        self,
        app,  # type: ignore[no-untyped-def]
        *,
        requests_per_minute: int = 240,
        auth_requests_per_minute: int = 20,
    ) -> None:
        super().__init__(app)
        self.limit = max(requests_per_minute, 1)
        self.auth_limit = max(auth_requests_per_minute, 1)

    @staticmethod
    def _is_auth_route(path: str) -> bool:
        return "/auth/login" in path or "/auth/register" in path or "/auth/refresh" in path

    def _increment_bucket(self, bucket_key: str, now: datetime, expires_at: datetime) -> int:
        with SessionLocal() as db:
            stmt = (
                pg_insert(RateLimitBucket)
                .values(bucket_key=bucket_key, hits=1, expires_at=expires_at)
                .on_conflict_do_update(
                    index_elements=["bucket_key"],
                    set_={"hits": RateLimitBucket.hits + 1, "expires_at": expires_at},
                )
                .returning(RateLimitBucket.hits)
            )
            hits = db.scalar(stmt)
            # Periodically prune expired buckets without unbounded growth.
            if (hits or 0) == 1:
                db.execute(delete(RateLimitBucket).where(RateLimitBucket.expires_at < now))
            db.commit()
            return int(hits or 1)

    async def dispatch(self, request: Request, call_next):  # type: ignore[no-untyped-def]
        path = request.url.path
        if path.endswith("/health") or path.endswith("/ready"):
            return await call_next(request)

        client = request.client.host if request.client else "unknown"
        is_auth = self._is_auth_route(path)
        limit = self.auth_limit if is_auth else self.limit
        scope = "auth" if is_auth else "api"

        now = datetime.now(UTC)
        window_epoch = int(now.timestamp()) // 60
        bucket_key = f"{scope}:{client}:{window_epoch}"[:160]
        expires_at = datetime.fromtimestamp((window_epoch + 2) * 60, tz=UTC)

        try:
            hits = self._increment_bucket(bucket_key, now, expires_at)
        except SQLAlchemyError:
            logger.warning("rate_limit_db_unavailable", extra={"scope": scope})
            return await call_next(request)

        if hits > limit:
            return JSONResponse(
                status_code=429,
                content={
                    "error": {
                        "code": "rate_limited",
                        "message": "Too many requests. Please retry shortly.",
                        "details": {"limit_per_minute": limit, "scope": scope},
                    }
                },
                headers={"Retry-After": "60"},
            )
        return await call_next(request)
