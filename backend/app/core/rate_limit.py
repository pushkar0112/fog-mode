"""Simple in-process rate limiting.

Suitable for local development only. In a multi-process deployment this should
be replaced by a shared store (e.g. Redis or an API gateway policy).
"""

from __future__ import annotations

import time
from collections import defaultdict, deque

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse


class RateLimitMiddleware(BaseHTTPMiddleware):
    def __init__(self, app, *, requests_per_minute: int = 240) -> None:  # type: ignore[no-untyped-def]
        super().__init__(app)
        self.limit = max(requests_per_minute, 1)
        self.window = 60.0
        self.hits: dict[str, deque[float]] = defaultdict(deque)

    async def dispatch(self, request: Request, call_next):  # type: ignore[no-untyped-def]
        if request.url.path.endswith("/health"):
            return await call_next(request)

        client = request.client.host if request.client else "unknown"
        now = time.monotonic()
        bucket = self.hits[client]
        while bucket and now - bucket[0] > self.window:
            bucket.popleft()
        if len(bucket) >= self.limit:
            return JSONResponse(
                status_code=429,
                content={
                    "error": {
                        "code": "rate_limited",
                        "message": "Too many requests. Please retry shortly.",
                        "details": {"limit_per_minute": self.limit},
                    }
                },
                headers={"Retry-After": "60"},
            )
        bucket.append(now)
        return await call_next(request)
