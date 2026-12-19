"""Dedicated asynchronous HTTP client for the RailRadar REST API."""

from __future__ import annotations

import asyncio
import concurrent.futures
import logging
import re
from collections.abc import Coroutine
from dataclasses import dataclass
from datetime import date
from typing import Any
from urllib.parse import quote

import httpx

from app.services.train_data.quota import RailRadarQuotaManager, categorize_endpoint

logger = logging.getLogger(__name__)

_BEARER_RE = re.compile(r"Bearer\s+\S+", re.IGNORECASE)


def _sanitize_message(message: str, api_key: str) -> str:
    """Ensure credentials never appear in logs or exception messages."""
    sanitized = _BEARER_RE.sub("Bearer [REDACTED]", message)
    if api_key:
        sanitized = sanitized.replace(api_key, "[REDACTED]")
    return sanitized


class RailRadarError(RuntimeError):
    """Base error for RailRadar client failures."""

    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class RailRadarConfigError(RailRadarError):
    """Raised when RailRadar is configured without required settings."""


class RailRadarAuthError(RailRadarError):
    """Raised on 401/403 authentication or authorization failures."""


class RailRadarNotFoundError(RailRadarError):
    """Raised on 404 resource not found."""


class RailRadarValidationError(RailRadarError):
    """Raised on 422 validation failures."""


class RailRadarRateLimitError(RailRadarError):
    """Raised on 429 rate-limit responses."""

    def __init__(self, message: str, *, retry_after_seconds: float | None = None) -> None:
        super().__init__(message, status_code=429)
        self.retry_after_seconds = retry_after_seconds


class RailRadarUpstreamError(RailRadarError):
    """Raised on 5xx upstream failures."""


class RailRadarTimeoutError(RailRadarError):
    """Raised when requests to RailRadar time out."""


class RailRadarConnectionError(RailRadarError):
    """Raised on network/connection errors to RailRadar."""


class RailRadarResponseError(RailRadarError):
    """Raised when RailRadar returns malformed JSON or an invalid envelope."""


@dataclass(frozen=True)
class RailRadarEnvelope:
    data: Any
    meta: dict[str, Any]
    headers: dict[str, str]


class RailRadarClient:
    """Async HTTP client for https://api.railradar.in with retries & quota tracking."""

    def __init__(
        self,
        *,
        api_key: str,
        base_url: str = "https://api.railradar.in",
        timeout_seconds: float = 10.0,
        max_retries: int = 2,
        backoff_base_seconds: float = 0.5,
        quota_manager: RailRadarQuotaManager | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        cleaned_key = (api_key or "").strip()
        if not cleaned_key:
            raise RailRadarConfigError(
                "RAILRADAR_API_KEY is required when TRAIN_DATA_PROVIDER=railradar."
            )
        cleaned_url = (base_url or "https://api.railradar.in").strip().rstrip("/")
        if not cleaned_url.startswith("https://"):
            raise RailRadarConfigError(
                "RAILRADAR_BASE_URL must use HTTPS (e.g. https://api.railradar.in)."
            )

        self._api_key = cleaned_key
        self.base_url = cleaned_url
        self.timeout_seconds = max(1.0, float(timeout_seconds))
        self.max_retries = max(0, int(max_retries))
        self.backoff_base_seconds = max(0.0, float(backoff_base_seconds))
        self.quota = quota_manager or RailRadarQuotaManager()
        self._transport = transport

    def _build_client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=self.base_url,
            timeout=httpx.Timeout(self.timeout_seconds),
            headers={
                "Authorization": f"Bearer {self._api_key}",
                "Accept": "application/json",
            },
            transport=self._transport,
        )

    @staticmethod
    def _parse_retry_after(headers: httpx.Headers) -> float | None:
        raw = headers.get("Retry-After") or headers.get("retry-after")
        if not raw:
            return None
        try:
            return max(0.0, float(raw.strip()))
        except ValueError:
            return None

    async def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, str] | None = None,
        essential: bool = True,
    ) -> RailRadarEnvelope:
        last_exc: RailRadarError | None = None

        async with self._build_client() as client:
            category = categorize_endpoint(path)
            for attempt in range(self.max_retries + 1):
                reservation = self.quota.reserve_quota(
                    path, category=category, essential=essential
                )
                try:
                    response = await client.request(method, path, params=params)
                except httpx.TimeoutException as exc:
                    self.quota.finalize_attempt(
                        reservation, status_code=None, succeeded=False
                    )
                    last_exc = RailRadarTimeoutError(
                        _sanitize_message(
                            f"RailRadar request timed out for {path}.", self._api_key
                        )
                    )
                    if attempt < self.max_retries:
                        await asyncio.sleep(self.backoff_base_seconds * (2**attempt))
                        continue
                    raise last_exc from exc
                except httpx.HTTPError as exc:
                    self.quota.finalize_attempt(
                        reservation, status_code=None, succeeded=False
                    )
                    last_exc = RailRadarConnectionError(
                        _sanitize_message(
                            f"RailRadar connection error for {path}: {type(exc).__name__}",
                            self._api_key,
                        )
                    )
                    if attempt < self.max_retries:
                        await asyncio.sleep(self.backoff_base_seconds * (2**attempt))
                        continue
                    raise last_exc from exc

                headers_dict = {k: v for k, v in response.headers.items()}
                status = response.status_code
                self.quota.finalize_attempt(
                    reservation,
                    status_code=status,
                    succeeded=200 <= status < 300,
                    headers=headers_dict,
                )
                if status in (401, 403):
                    raise RailRadarAuthError(
                        "RailRadar authentication failed; check RAILRADAR_API_KEY.",
                        status_code=status,
                    )
                if status == 404:
                    raise RailRadarNotFoundError(
                        f"RailRadar resource not found for {path}.",
                        status_code=404,
                    )
                if status == 422:
                    raise RailRadarValidationError(
                        f"RailRadar rejected request parameters for {path}.",
                        status_code=422,
                    )
                if status == 429:
                    retry_after = self._parse_retry_after(response.headers)
                    raise RailRadarRateLimitError(
                        "RailRadar rate limit exceeded (429).",
                        retry_after_seconds=retry_after,
                    )
                if 500 <= status < 600:
                    last_exc = RailRadarUpstreamError(
                        f"RailRadar upstream error ({status}) for {path}.",
                        status_code=status,
                    )
                    if attempt < self.max_retries:
                        await asyncio.sleep(self.backoff_base_seconds * (2**attempt))
                        continue
                    raise last_exc
                if status < 200 or status >= 300:
                    raise RailRadarError(
                        f"Unexpected RailRadar HTTP status {status} for {path}.",
                        status_code=status,
                    )

                try:
                    payload = response.json()
                except ValueError as exc:
                    raise RailRadarResponseError(
                        f"RailRadar returned malformed JSON for {path}."
                    ) from exc

                if not isinstance(payload, dict) or payload.get("success") is not True:
                    raise RailRadarResponseError(
                        f"RailRadar returned an invalid or unsuccessful envelope for {path}."
                    )
                if "data" not in payload:
                    raise RailRadarResponseError(
                        f"RailRadar response envelope missing 'data' for {path}."
                    )

                meta = payload.get("meta")
                return RailRadarEnvelope(
                    data=payload["data"],
                    meta=meta if isinstance(meta, dict) else {},
                    headers=headers_dict,
                )

        assert last_exc is not None
        raise last_exc

    # -------------------------------------------------------------- endpoints
    async def get_train_schedule(self, train_number: str) -> RailRadarEnvelope:
        encoded = quote(train_number.strip().upper(), safe="")
        return await self._request("GET", f"/v1/trains/{encoded}", essential=True)

    async def get_train_live(
        self, train_number: str, service_date: date
    ) -> RailRadarEnvelope:
        encoded = quote(train_number.strip().upper(), safe="")
        return await self._request(
            "GET",
            f"/v1/trains/{encoded}/live",
            params={"date": service_date.isoformat()},
            essential=True,
        )

    async def search_trains(self, query: str) -> RailRadarEnvelope:
        return await self._request(
            "GET",
            "/v1/lookup/search/trains",
            params={"q": query.strip()},
            essential=False,
        )

    async def search_stations(self, query: str) -> RailRadarEnvelope:
        return await self._request(
            "GET",
            "/v1/lookup/search/stations",
            params={"q": query.strip()},
            essential=False,
        )

    async def trains_between(self, from_code: str, to_code: str) -> RailRadarEnvelope:
        from_enc = quote(from_code.strip().upper(), safe="")
        to_enc = quote(to_code.strip().upper(), safe="")
        return await self._request(
            "GET",
            f"/v1/trains/between/{from_enc}/{to_enc}",
            essential=False,
        )


def run_sync[T](coro: Coroutine[Any, Any, T]) -> T:
    """Execute an async client coroutine from synchronous TrainDataProvider methods."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, coro).result()
