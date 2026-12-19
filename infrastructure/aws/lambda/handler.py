"""AWS Lambda handler for EventBridge-triggered Fog Mode monitoring.

This module uses the Python standard library plus optional boto3 at runtime.
It never calls RailRadar directly. It calls the Fog Mode internal monitoring
endpoint with HMAC authentication, publishes claimed notification outbox rows
to Amazon SNS, and acknowledges the delivery result back to the backend.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

_RETRYABLE_HTTP_STATUS = {408, 425, 429}
_SECRET_CACHE: dict[str, str] = {}


class RetryableInvocationError(RuntimeError):
    """Raised on transient failures so Lambda/EventBridge retries safely."""

    def __init__(self, result: dict[str, Any]) -> None:
        super().__init__(str(result.get("error", "retryable invocation error")))
        self.result = result


def _log(level: str, message: str, **fields: Any) -> None:
    payload = {
        "timestamp": datetime.now(UTC).isoformat(),
        "level": level,
        "message": message,
        "logger": "fogmode.aws.lambda",
    }
    payload.update({key: value for key, value in fields.items() if value is not None})
    print(json.dumps(payload, default=str), flush=True)


def _event_time_valid(value: Any) -> bool:
    if not isinstance(value, str) or not value.strip():
        return False
    cleaned = value.strip()
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    try:
        datetime.fromisoformat(cleaned)
    except ValueError:
        return False
    return True


def validate_event(event: Any) -> tuple[str, str]:
    """Validate an EventBridge event; return (event_id, detail_type)."""
    if not isinstance(event, dict):
        raise TypeError("event must be a JSON object")
    source = event.get("source")
    detail_type = event.get("detail-type")
    event_id = event.get("id")
    if source not in {"aws.events", "fogmode.monitoring"}:
        raise ValueError("unsupported event source")
    if detail_type not in {
        "Scheduled Event",
        "Fog Mode Monitoring Cycle",
        "fogmode.monitoring",
    }:
        raise ValueError("unsupported event detail-type")
    if not isinstance(event_id, str) or not event_id.strip() or len(event_id) > 128:
        raise ValueError("event id is required and must be at most 128 characters")
    if not _event_time_valid(event.get("time")):
        raise ValueError("event time is required and must be ISO-8601")
    detail = event.get("detail")
    if detail is not None and not isinstance(detail, dict):
        raise ValueError("event detail must be an object")
    if isinstance(detail, dict) and detail.get("action") not in {None, "run_monitoring"}:
        raise ValueError("unsupported event action")
    return event_id.strip(), str(detail_type)


def build_signature(secret: str, timestamp: str, event_id: str, body: bytes) -> str:
    """Match the backend's canonical HMAC-SHA256 signature exactly."""
    message = f"{timestamp}\n{event_id}\n".encode() + body
    return hmac.new(secret.encode("utf-8"), message, hashlib.sha256).hexdigest()


def _load_hmac_secret(secret_provider: Callable[[], str] | None = None) -> str:
    if secret_provider is not None:
        return secret_provider().strip()
    direct = (os.environ.get("FOGMODE_HMAC_SECRET") or "").strip()
    if direct:
        return direct
    secret_arn = (os.environ.get("FOGMODE_HMAC_SECRET_ARN") or "").strip()
    if not secret_arn:
        raise RuntimeError("FOGMODE_HMAC_SECRET_ARN or FOGMODE_HMAC_SECRET is required")
    if secret_arn in _SECRET_CACHE:
        return _SECRET_CACHE[secret_arn]
    import boto3

    client = boto3.client(
        "secretsmanager",
        region_name=os.environ.get("AWS_REGION") or "ap-south-1",
    )
    response = client.get_secret_value(SecretId=secret_arn)
    raw = response.get("SecretString") or ""
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, dict):
            raw = parsed.get("hmac_secret") or parsed.get("secret") or parsed.get("value") or ""
    except (TypeError, ValueError):
        pass
    secret = str(raw).strip()
    if len(secret) < 32:
        raise RuntimeError("HMAC secret must be at least 32 characters")
    _SECRET_CACHE[secret_arn] = secret
    return secret


def _validate_backend_url(url: str) -> str:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme == "https" and parsed.netloc:
        return url
    if parsed.scheme == "http" and parsed.hostname in {"localhost", "127.0.0.1"}:
        return url
    raise RuntimeError("Backend URL must use HTTPS")


def _delivery_ack_url(backend_url: str) -> str:
    configured = (os.environ.get("FOGMODE_BACKEND_DELIVERY_ACK_URL") or "").strip()
    if configured:
        return _validate_backend_url(configured)
    suffix = "/monitoring/run"
    if backend_url.endswith(suffix):
        derived = backend_url[: -len(suffix)] + "/notifications/delivery"
        return _validate_backend_url(derived)
    raise RuntimeError(
        "FOGMODE_BACKEND_DELIVERY_ACK_URL is required when monitoring URL "
        "does not end with /monitoring/run"
    )


def _default_http_post(
    url: str,
    body: bytes,
    headers: dict[str, str],
    timeout_seconds: float,
) -> tuple[int, bytes]:
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
        return int(response.status), response.read(2_000_000)


def _signed_headers(
    secret: str,
    event_id: str,
    request_id: str,
    body: bytes,
) -> dict[str, str]:
    timestamp = str(int(time.time()))
    return {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "X-FogMode-Timestamp": timestamp,
        "X-FogMode-Event-Id": event_id,
        "X-FogMode-Signature": build_signature(secret, timestamp, event_id, body),
        "X-FogMode-Request-Id": request_id,
    }


def _invoke_backend(
    *,
    url: str,
    body: bytes,
    event_id: str,
    request_id: str,
    secret: str,
    timeout_seconds: float,
    http_post: Callable[[str, bytes, dict[str, str], float], tuple[int, bytes]],
) -> dict[str, Any]:
    headers = _signed_headers(secret, event_id, request_id, body)
    try:
        status, raw = http_post(url, body, headers, timeout_seconds)
    except TimeoutError as exc:
        raise RetryableInvocationError(
            {
                "status": "backend_timeout",
                "ok": False,
                "event_id": event_id,
                "request_id": request_id,
                "error": "backend request timed out",
            }
        ) from exc
    except urllib.error.URLError as exc:
        if isinstance(exc.reason, TimeoutError):
            raise RetryableInvocationError(
                {
                    "status": "backend_timeout",
                    "ok": False,
                    "event_id": event_id,
                    "request_id": request_id,
                    "error": "backend request timed out",
                }
            ) from exc
        raise RetryableInvocationError(
            {
                "status": "backend_unreachable",
                "ok": False,
                "event_id": event_id,
                "request_id": request_id,
                "error": type(exc).__name__,
            }
        ) from exc
    except OSError as exc:
        raise RetryableInvocationError(
            {
                "status": "backend_unreachable",
                "ok": False,
                "event_id": event_id,
                "request_id": request_id,
                "error": type(exc).__name__,
            }
        ) from exc

    if status < 200 or status >= 300:
        retryable = status >= 500 or status in _RETRYABLE_HTTP_STATUS
        result = {
            "status": "backend_error",
            "ok": False,
            "event_id": event_id,
            "request_id": request_id,
            "status_code": status,
            "retryable": retryable,
        }
        if retryable:
            raise RetryableInvocationError(result)
        return result

    try:
        parsed = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise RetryableInvocationError(
            {
                "status": "invalid_backend_response",
                "ok": False,
                "event_id": event_id,
                "request_id": request_id,
                "error": type(exc).__name__,
            }
        ) from exc
    if not isinstance(parsed, dict):
        raise RetryableInvocationError(
            {
                "status": "invalid_backend_response",
                "ok": False,
                "event_id": event_id,
                "request_id": request_id,
                "error": "backend response was not a JSON object",
            }
        )
    return parsed


def _acknowledge_delivery(
    *,
    url: str,
    results: list[dict[str, Any]],
    event_id: str,
    request_id: str,
    secret: str,
    timeout_seconds: float,
    http_post: Callable[[str, bytes, dict[str, str], float], tuple[int, bytes]],
) -> dict[str, Any]:
    body = json.dumps({"results": results}, separators=(",", ":")).encode("utf-8")
    headers = _signed_headers(secret, event_id, request_id, body)
    try:
        status, raw = http_post(url, body, headers, timeout_seconds)
    except (TimeoutError, OSError) as exc:
        raise RetryableInvocationError(
            {
                "status": "delivery_ack_failed",
                "ok": False,
                "event_id": event_id,
                "request_id": request_id,
                "error": type(exc).__name__,
            }
        ) from exc
    if status < 200 or status >= 300:
        retryable = status >= 500 or status in _RETRYABLE_HTTP_STATUS
        result = {
            "status": "delivery_ack_error",
            "ok": False,
            "event_id": event_id,
            "request_id": request_id,
            "status_code": status,
            "retryable": retryable,
        }
        if retryable:
            raise RetryableInvocationError(result)
        return result
    try:
        parsed = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise RetryableInvocationError(
            {
                "status": "invalid_delivery_ack_response",
                "ok": False,
                "event_id": event_id,
                "request_id": request_id,
                "error": type(exc).__name__,
            }
        ) from exc
    if not isinstance(parsed, dict):
        raise RetryableInvocationError(
            {
                "status": "invalid_delivery_ack_response",
                "ok": False,
                "event_id": event_id,
                "request_id": request_id,
                "error": "delivery ack response was not a JSON object",
            }
        )
    return parsed


def _sns_subject(title: str) -> str:
    ascii_title = "".join(character if 32 <= ord(character) < 127 else " " for character in title)
    return " ".join(ascii_title.split())[:100] or "Fog Mode alert"


def _deliver_batch(
    delivery_batch: list[dict[str, Any]],
    *,
    sns_client: Any | None = None,
) -> dict[str, Any]:
    """Publish claimed outbox rows to SNS and build backend acknowledgement records."""
    topic_arn = (os.environ.get("SNS_TOPIC_ARN") or "").strip()
    recipient = (os.environ.get("SNS_DEMO_RECIPIENT_ID") or "").strip()
    if not delivery_batch:
        return {
            "skipped": True,
            "reason": "no_pending_notifications",
            "published": 0,
            "failed": 0,
            "results": [],
        }
    client = sns_client
    if topic_arn and client is None:
        import boto3

        client = boto3.client(
            "sns",
            region_name=os.environ.get("AWS_REGION") or "ap-south-1",
        )
    published = 0
    failed = 0
    results: list[dict[str, Any]] = []
    for item in delivery_batch:
        if not isinstance(item, dict):
            failed += 1
            continue
        outbox_id = item.get("outbox_id")
        claim_token = item.get("claim_token")
        notification = item.get("notification")
        if not outbox_id or not claim_token or not isinstance(notification, dict):
            failed += 1
            _log("ERROR", "invalid_delivery_batch_item", outbox_id=outbox_id)
            continue
        if recipient and item.get("recipient_id") != recipient:
            failed += 1
            results.append({
                "outbox_id": outbox_id,
                "claim_token": claim_token,
                "status": "failed",
                "error": "recipient_not_configured",
            })
            continue
        if not topic_arn:
            failed += 1
            results.append(
                {
                    "outbox_id": outbox_id,
                    "claim_token": claim_token,
                    "status": "failed",
                    "error": "sns_topic_not_configured",
                }
            )
            continue
        message = {
            "notification_id": notification.get("id"),
            "journey_reference": notification.get("journey_reference"),
            "risk_level": notification.get("risk_level"),
            "reason": notification.get("reason"),
            "timestamp": notification.get("timestamp"),
            "type": notification.get("type"),
            "severity": notification.get("severity"),
            "title": notification.get("title"),
            "message": notification.get("message"),
            "simulated": notification.get("simulated"),
        }
        try:
            body = json.dumps(message, separators=(",", ":"), sort_keys=True)
            if recipient:
                label = "Fog Mode demo (simulated)" if message["simulated"] else "Fog Mode"
                lines = [label, message["title"], message["message"]]
                if message["reason"] != message["message"]:
                    lines.append(message["reason"])
                lines.append("Open Fog Mode to check your connection and alternatives.")
                body = "\n\n".join(str(line) for line in lines if line)
            response = client.publish(
                TopicArn=topic_arn,
                Subject=_sns_subject(str(notification.get("title") or "Fog Mode alert")),
                Message=body,
                MessageAttributes={
                    "notification_type": {
                        "DataType": "String",
                        "StringValue": str(notification.get("type") or "unknown")[:256],
                    },
                    "severity": {
                        "DataType": "String",
                        "StringValue": str(notification.get("severity") or "info")[:256],
                    },
                    "fogmode_notification_id": {
                        "DataType": "String",
                        "StringValue": str(notification.get("id") or "")[:256],
                    },
                },
            )
            if isinstance(response, dict):
                published += 1
                results.append(
                    {
                        "outbox_id": outbox_id,
                        "claim_token": claim_token,
                        "status": "delivered",
                        "sns_message_id": response.get("MessageId"),
                    }
                )
            else:
                failed += 1
                results.append(
                    {
                        "outbox_id": outbox_id,
                        "claim_token": claim_token,
                        "status": "failed",
                        "error": "invalid_sns_response",
                    }
                )
        except Exception as exc:  # noqa: BLE001 - SNS failures must be reported
            failed += 1
            results.append(
                {
                    "outbox_id": outbox_id,
                    "claim_token": claim_token,
                    "status": "failed",
                    "error": type(exc).__name__,
                }
            )
            _log(
                "ERROR",
                "sns_publish_failed",
                notification_id=notification.get("id"),
                journey_reference=notification.get("journey_reference"),
                outbox_id=outbox_id,
                error=type(exc).__name__,
            )
    return {"skipped": False, "published": published, "failed": failed, "results": results}


def handler(
    event: Any,
    context: Any = None,
    *,
    http_post: Callable[[str, bytes, dict[str, str], float], tuple[int, bytes]] | None = None,
    sns_client: Any | None = None,
    secret_provider: Callable[[], str] | None = None,
) -> dict[str, Any]:
    """EventBridge target entry point."""
    request_id = getattr(context, "aws_request_id", None) or uuid.uuid4().hex
    try:
        event_id, detail_type = validate_event(event)
    except (TypeError, ValueError) as exc:
        result = {
            "status": "invalid_event",
            "ok": False,
            "request_id": request_id,
            "error": str(exc),
        }
        _log("WARNING", "invalid_eventbridge_event", request_id=request_id, error=str(exc))
        return result

    try:
        backend_url = _validate_backend_url(
            (os.environ.get("FOGMODE_BACKEND_MONITORING_URL") or "").strip()
        )
        ack_url = _delivery_ack_url(backend_url)
        secret = _load_hmac_secret(secret_provider)
        if len(secret) < 32:
            raise RuntimeError("HMAC secret must be at least 32 characters")
        timeout_seconds = max(1.0, float(os.environ.get("FOGMODE_BACKEND_TIMEOUT_SECONDS") or 20))
    except Exception as exc:  # noqa: BLE001 - return a structured config failure
        result = {
            "status": "configuration_error",
            "ok": False,
            "event_id": event_id,
            "request_id": request_id,
            "error": str(exc),
        }
        _log(
            "ERROR",
            "lambda_configuration_error",
            event_id=event_id,
            request_id=request_id,
            error=str(exc),
        )
        return result

    body = json.dumps(
        {
            "event_id": event_id,
            "detail_type": detail_type,
            "request_id": request_id,
        },
        separators=(",", ":"),
    ).encode("utf-8")
    post = http_post or _default_http_post
    _log("INFO", "monitoring_invocation_started", event_id=event_id, request_id=request_id)
    try:
        backend_result = _invoke_backend(
            url=backend_url,
            body=body,
            event_id=event_id,
            request_id=request_id,
            secret=secret,
            timeout_seconds=timeout_seconds,
            http_post=post,
        )
    except RetryableInvocationError as exc:
        _log(
            "ERROR",
            "monitoring_invocation_retryable_failure",
            event_id=event_id,
            request_id=request_id,
            status=exc.result.get("status"),
            status_code=exc.result.get("status_code"),
        )
        raise

    if backend_result.get("status") == "backend_error":
        _log(
            "WARNING",
            "monitoring_invocation_rejected",
            event_id=event_id,
            request_id=request_id,
            status_code=backend_result.get("status_code"),
            retryable=backend_result.get("retryable"),
        )
        return backend_result

    raw_batch = backend_result.get("delivery_batch")
    delivery_batch = raw_batch if isinstance(raw_batch, list) else []
    sns_result = _deliver_batch(delivery_batch, sns_client=sns_client)
    ack_result: dict[str, Any] | None = None
    if sns_result["results"]:
        try:
            ack_result = _acknowledge_delivery(
                url=ack_url,
                results=sns_result["results"],
                event_id=event_id,
                request_id=request_id,
                secret=secret,
                timeout_seconds=timeout_seconds,
                http_post=post,
            )
        except RetryableInvocationError as exc:
            _log(
                "ERROR",
                "delivery_ack_retryable_failure",
                event_id=event_id,
                request_id=request_id,
                status=exc.result.get("status"),
                status_code=exc.result.get("status_code"),
            )
            raise

    backend_errors = int(backend_result.get("errors") or 0)
    sns_failed = int(sns_result.get("failed") or 0)
    ack_failed = bool(ack_result is not None and ack_result.get("ok") is False)
    ok = (
        not backend_errors
        and sns_failed == 0
        and not ack_failed
        and (ack_result is not None or not sns_result["results"])
    )
    result = {
        "status": "completed" if ok else "partial_failure",
        "ok": ok,
        "event_id": event_id,
        "request_id": request_id,
        "backend_status": backend_result.get("status"),
        "duplicate": bool(backend_result.get("duplicate", False)),
        "cycle_id": backend_result.get("cycle_id"),
        "eligible": backend_result.get("eligible"),
        "checked": backend_result.get("checked"),
        "skipped_locked": backend_result.get("skipped_locked"),
        "stopped_quota": backend_result.get("stopped_quota"),
        "errors": backend_errors,
        "notifications_created": len(backend_result.get("notifications") or []),
        "delivery_batch_count": len(delivery_batch),
        "sns": {
            "skipped": bool(sns_result.get("skipped")),
            "reason": sns_result.get("reason"),
            "published": int(sns_result.get("published") or 0),
            "failed": sns_failed,
        },
        "delivery_ack": ack_result,
    }
    if sns_failed:
        retryable_result = {
            **result,
            "status": "sns_delivery_failed",
            "ok": False,
            "retryable": True,
            "error": "SNS delivery failed; pending notifications remain in the outbox",
        }
        _log(
            "ERROR",
            "monitoring_invocation_retryable_failure",
            event_id=event_id,
            request_id=request_id,
            status=retryable_result["status"],
            sns_published=result["sns"]["published"],
            sns_failed=sns_failed,
        )
        raise RetryableInvocationError(retryable_result)

    _log(
        "INFO" if ok else "WARNING",
        "monitoring_invocation_completed",
        event_id=event_id,
        request_id=request_id,
        cycle_id=result["cycle_id"],
        checked=result["checked"],
        errors=backend_errors,
        stopped_quota=result["stopped_quota"],
        sns_published=result["sns"]["published"],
        sns_failed=sns_failed,
        delivery_batch_count=len(delivery_batch),
    )
    return result
