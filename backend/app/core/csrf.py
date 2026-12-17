"""Double-submit CSRF and Origin validation middleware for cookie-authenticated requests."""

from __future__ import annotations

import hmac
from urllib.parse import urlparse

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

from app.core.config import settings
from app.core.security import ACCESS_COOKIE_NAME, CSRF_COOKIE_NAME, REFRESH_COOKIE_NAME

_UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
_EXEMPT_PATHS = {"/api/v1/auth/login", "/api/v1/auth/register"}


def _origin_from_headers(request: Request) -> str | None:
    origin = request.headers.get("origin")
    if origin:
        return origin.strip().rstrip("/")
    referer = request.headers.get("referer")
    if referer:
        parsed = urlparse(referer)
        if parsed.scheme and parsed.netloc:
            return f"{parsed.scheme}://{parsed.netloc}"
    return None


def _is_allowed_origin(request: Request, origin: str) -> bool:
    allowed = {item.rstrip("/") for item in settings.cors_origin_list}
    host = request.headers.get("host")
    if host:
        allowed.add(f"http://{host}")
        allowed.add(f"https://{host}")
    return origin in allowed


class CSRFMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):  # type: ignore[no-untyped-def]
        if request.method.upper() not in _UNSAFE_METHODS:
            return await call_next(request)

        origin = _origin_from_headers(request)
        if origin is not None and not _is_allowed_origin(request, origin):
            return JSONResponse(
                status_code=403,
                content={
                    "error": {
                        "code": "csrf_origin_rejected",
                        "message": "Cross-origin state-changing request rejected.",
                        "details": {},
                    }
                },
            )

        path = request.url.path
        if path in _EXEMPT_PATHS:
            return await call_next(request)

        has_auth_cookie = bool(
            request.cookies.get(ACCESS_COOKIE_NAME) or request.cookies.get(REFRESH_COOKIE_NAME)
        )
        has_bearer = (request.headers.get("authorization") or "").lower().startswith("bearer ")
        if has_auth_cookie and not has_bearer:
            cookie_csrf = request.cookies.get(CSRF_COOKIE_NAME) or ""
            header_csrf = request.headers.get("x-csrf-token") or ""
            if not cookie_csrf or not header_csrf or not hmac.compare_digest(
                cookie_csrf, header_csrf
            ):
                return JSONResponse(
                    status_code=403,
                    content={
                        "error": {
                            "code": "csrf_validation_failed",
                            "message": "Missing or invalid CSRF token.",
                            "details": {},
                        }
                    },
                )

        return await call_next(request)
