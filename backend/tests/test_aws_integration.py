"""Phase 10B AWS integration tests: HMAC, idempotency, outbox, Lambda, and SNS.

All AWS and RailRadar interactions are mocked. No real AWS credentials, SNS
topics, or RailRadar requests are used.
"""

from __future__ import annotations

import concurrent.futures
import importlib.util
import json
import threading
import time
import urllib.error
import urllib.parse
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import pytest
from sqlalchemy import delete, func, select

from app.core.config import Settings, settings
from app.core.constants import MonitoringState, NotificationSeverity, NotificationType
from app.core.internal_auth import (
    EVENT_ID_HEADER,
    SIGNATURE_HEADER,
    TIMESTAMP_HEADER,
    build_internal_signature,
    verify_internal_signature,
)
from app.db.seed import ensure_demo_user, upsert_stations, upsert_trains
from app.db.session import SessionLocal
from app.models import (
    AwsMonitoringEvent,
    Journey,
    JourneyLeg,
    MonitoringSchedulerState,
    Notification,
    NotificationDeliveryOutbox,
    TrainStatusSnapshot,
    User,
)
from app.services.monitoring_scheduler import activate_monitoring, run_monitoring_cycle
from app.services.notifications.outbox import (
    acknowledge_delivery_results,
    claim_pending_deliveries,
)
from app.services.notifications.service import NotificationService
from app.services.train_data.quota import RailRadarQuotaManager
from app.services.train_data.railradar import RailRadarProvider
from app.services.train_data.railradar_client import RailRadarClient
from app.services.train_data.service import TrainDataService

IST = ZoneInfo("Asia/Kolkata")
SECRET = "fogmode-test-internal-secret-value-0123456789abcdef"
TOPIC_ARN = "arn:aws:sns:ap-south-1:123456789012:fogmode-alerts"

_HANDLER_PATH = (
    Path(__file__).resolve().parents[2] / "infrastructure" / "aws" / "lambda" / "handler.py"
)
_spec = importlib.util.spec_from_file_location("fogmode_aws_lambda_handler", _HANDLER_PATH)
assert _spec is not None and _spec.loader is not None
lambda_handler = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(lambda_handler)


def _signed_headers(
    event_id: str,
    body: bytes,
    *,
    secret: str = SECRET,
    timestamp: int | None = None,
) -> dict[str, str]:
    ts = str(int(time.time()) if timestamp is None else timestamp)
    return {
        "Content-Type": "application/json",
        TIMESTAMP_HEADER: ts,
        EVENT_ID_HEADER: event_id,
        SIGNATURE_HEADER: build_internal_signature(secret, ts, event_id, body),
        "X-FogMode-Request-Id": f"request-{event_id}",
    }


def _event(event_id: str = "evt-aws-1") -> dict:
    return {
        "version": "0",
        "id": event_id,
        "detail-type": "Scheduled Event",
        "source": "aws.events",
        "account": "123456789012",
        "time": "2026-12-18T12:00:00Z",
        "region": "ap-south-1",
        "resources": [],
        "detail": {},
    }


def _notification_payload() -> dict:
    return {
        "id": "notification-1",
        "journey_reference": "journey-1",
        "risk_level": "caution",
        "reason": "Transfer buffer is below the caution threshold.",
        "timestamp": "2026-12-18T12:00:00+00:00",
        "type": "risk_change",
        "severity": "warning",
        "title": "Connection needs attention at MAS",
        "message": "Risk changed from safe to caution.",
        "simulated": True,
    }


def _delivery_item(outbox_id: str = "11111111-1111-1111-1111-111111111111") -> dict:
    return {
        "outbox_id": outbox_id,
        "notification_id": "notification-1",
        "claim_token": "claim-token-1",
        "attempt": 1,
        "event_id": "evt-aws-1",
        "notification": _notification_payload(),
    }


def _backend_result(*, with_batch: bool = True) -> dict:
    notification = _notification_payload()
    return {
        "status": "completed",
        "duplicate": False,
        "cycle_id": "cycle-1",
        "eligible": 1,
        "checked": 1,
        "skipped_locked": False,
        "stopped_quota": False,
        "errors": 0,
        "notifications": [notification] if with_batch else [],
        "delivery_batch": [_delivery_item()] if with_batch else [],
        "sns_outbox_enabled": with_batch,
    }


class FakeSnsClient:
    def __init__(self, *, fail: bool = False) -> None:
        self.fail = fail
        self.attempts = 0
        self.calls: list[dict] = []

    def publish(self, **kwargs):
        self.attempts += 1
        if self.fail:
            raise RuntimeError("sns unavailable")
        self.calls.append(kwargs)
        return {"MessageId": f"msg-{len(self.calls)}"}


def _create_monitored_journey(db, *, now: datetime, name: str, state: str = "active") -> Journey:
    user = ensure_demo_user(db)
    stations = upsert_stations(db)
    trains = {train.number: train for train in upsert_trains(db, stations)}
    dep1 = now + timedelta(hours=2)
    arr1 = dep1 + timedelta(hours=2)
    dep2 = arr1 + timedelta(minutes=90)
    arr2 = dep2 + timedelta(hours=2)
    journey = Journey(
        user_id=user.id,
        name=name,
        travel_date=dep1.astimezone(IST).date(),
        status="active",
        monitoring_state=MonitoringState.NOT_MONITORED.value,
    )
    db.add(journey)
    db.flush()
    db.add_all(
        [
            JourneyLeg(
                journey_id=journey.id,
                train_id=trains["FM1001"].id,
                from_station_id=stations["SBC"].id,
                to_station_id=stations["MAS"].id,
                sequence=0,
                service_date=dep1.astimezone(IST).date(),
                scheduled_departure=dep1,
                scheduled_arrival=arr1,
            ),
            JourneyLeg(
                journey_id=journey.id,
                train_id=trains["FM2001"].id,
                from_station_id=stations["MAS"].id,
                to_station_id=stations["BZA"].id,
                sequence=1,
                service_date=dep2.astimezone(IST).date(),
                scheduled_departure=dep2,
                scheduled_arrival=arr2,
            ),
        ]
    )
    db.commit()
    db.refresh(journey)
    if state == "active":
        activate_monitoring(db, journey, now=now)
    elif state == "paused":
        activate_monitoring(db, journey, now=now)
        journey.monitoring_state = MonitoringState.PAUSED.value
        db.commit()
    return journey


def _cleanup_journey(db, journey: Journey) -> None:
    db.execute(delete(Notification).where(Notification.journey_id == journey.id))
    db.execute(delete(Journey).where(Journey.id == journey.id))
    db.commit()


def _sns_notification_fields() -> dict:
    return {
        "notification_type": NotificationType.RISK_CHANGE,
        "severity": NotificationSeverity.WARNING,
        "title": "Connection needs attention at MAS",
        "message": "Risk changed from safe to caution.",
        "dedupe_key": f"aws-outbox-test:{time.time_ns()}",
        "payload": {
            "risk_level": "caution",
            "previous_risk": "safe",
            "reason": "Transfer buffer is below the caution threshold.",
            "simulated": True,
        },
    }


# ----------------------------------------------------------------- backend HMAC
def test_internal_endpoint_rejects_missing_bad_signature_stale_and_tampered(api, monkeypatch):
    monkeypatch.setattr(settings, "internal_hmac_secret", SECRET)
    body = b'{"test":"auth"}'

    missing = api.post("/api/v1/internal/monitoring/run", content=body)
    assert missing.status_code == 401
    assert missing.json()["error"]["code"] == "internal_auth_required"

    headers = _signed_headers("evt-bad-signature", body)
    headers[SIGNATURE_HEADER] = "0" * 64
    bad_sig = api.post("/api/v1/internal/monitoring/run", content=body, headers=headers)
    assert bad_sig.status_code == 401
    assert bad_sig.json()["error"]["code"] == "internal_signature_invalid"
    assert SECRET not in bad_sig.text

    stale_headers = _signed_headers(
        "evt-stale-timestamp", body, timestamp=int(time.time()) - 1000
    )
    stale = api.post("/api/v1/internal/monitoring/run", content=body, headers=stale_headers)
    assert stale.status_code == 401
    assert stale.json()["error"]["code"] == "internal_timestamp_invalid"

    future_headers = _signed_headers(
        "evt-future-timestamp", body, timestamp=int(time.time()) + 1000
    )
    future = api.post("/api/v1/internal/monitoring/run", content=body, headers=future_headers)
    assert future.status_code == 401
    assert future.json()["error"]["code"] == "internal_timestamp_invalid"

    valid_headers = _signed_headers("evt-tampered-body", body)
    tampered = api.post(
        "/api/v1/internal/monitoring/run",
        content=b'{"test":"changed"}',
        headers=valid_headers,
    )
    assert tampered.status_code == 401
    assert tampered.json()["error"]["code"] == "internal_signature_invalid"

    long_id = api.post(
        "/api/v1/internal/monitoring/run",
        content=body,
        headers=_signed_headers("x" * 129, body),
    )
    assert long_id.status_code == 401
    assert long_id.json()["error"]["code"] == "internal_event_invalid"


def test_hmac_verification_uses_constant_time_compare(monkeypatch):
    import app.core.internal_auth as internal_auth

    secret = SECRET
    body = b'{"event_id":"evt-constant-time"}'
    timestamp = str(int(time.time()))
    headers = {
        TIMESTAMP_HEADER: timestamp,
        EVENT_ID_HEADER: "evt-constant-time",
        SIGNATURE_HEADER: build_internal_signature(
            secret, timestamp, "evt-constant-time", body
        ),
    }
    calls: list[tuple[str, str]] = []
    original = internal_auth.hmac.compare_digest

    def spy(left: str, right: str) -> bool:
        calls.append((left, right))
        return original(left, right)

    monkeypatch.setattr(internal_auth.hmac, "compare_digest", spy)
    monkeypatch.setattr(settings, "internal_hmac_secret", secret)
    event_id, _ = verify_internal_signature(headers, body, now_epoch=time.time())
    assert event_id == "evt-constant-time"
    assert len(calls) == 1
    assert calls[0][1] == headers[SIGNATURE_HEADER]


def test_internal_endpoint_requires_configured_secret(api, monkeypatch):
    monkeypatch.setattr(settings, "internal_hmac_secret", "")
    body = b"{}"
    res = api.post(
        "/api/v1/internal/monitoring/run",
        content=body,
        headers=_signed_headers("evt-no-secret", body),
    )
    assert res.status_code == 503
    assert res.json()["error"]["code"] == "internal_auth_not_configured"


def test_internal_endpoint_runs_existing_mock_monitoring_and_handles_replay(api, db, monkeypatch):
    monkeypatch.setattr(settings, "internal_hmac_secret", SECRET)
    monkeypatch.setattr(settings, "sns_outbox_enabled", False)
    # The endpoint checks completion against the real clock. Keep this trip upcoming.
    now = datetime.now(UTC)
    journey = _create_monitored_journey(db, now=now, name="AWS HMAC Monitoring Journey")
    event_id = "evt-valid-replay-001"
    body = json.dumps({"event_id": event_id}).encode()
    try:
        first = api.post(
            "/api/v1/internal/monitoring/run",
            content=body,
            headers=_signed_headers(event_id, body),
        )
        assert first.status_code == 200, first.text
        payload = first.json()
        assert payload["status"] == "completed"
        assert payload["checked"] >= 1
        assert str(journey.id) in payload["refreshed_journey_ids"]
        assert payload["delivery_batch"] == []
        assert payload["sns_outbox_enabled"] is False
        assert payload["duplicate"] is not True

        # Same EventBridge event id with a fresh timestamp is a replay and must not rerun.
        replay = api.post(
            "/api/v1/internal/monitoring/run",
            content=body,
            headers=_signed_headers(event_id, body),
        )
        assert replay.status_code == 200
        replay_payload = replay.json()
        assert replay_payload["status"] == "duplicate"
        assert replay_payload["duplicate"] is True
        assert replay_payload["cycle_id"] == payload["cycle_id"]
        receipts = db.scalar(
            select(func.count(AwsMonitoringEvent.event_id)).where(
                AwsMonitoringEvent.event_id == event_id
            )
        )
        assert receipts == 1
    finally:
        db.execute(delete(AwsMonitoringEvent).where(AwsMonitoringEvent.event_id == event_id))
        _cleanup_journey(db, journey)


def test_internal_duplicate_in_progress_and_lease_do_not_run_cycle(api, db, monkeypatch):
    monkeypatch.setattr(settings, "internal_hmac_secret", SECRET)
    event_id = "evt-in-progress-001"
    now = datetime.now(UTC)
    db.add(
        AwsMonitoringEvent(
            event_id=event_id,
            request_id="request-1",
            event_type="scheduled_monitoring",
            status="processing",
            result={},
            received_at=now,
            updated_at=now,
        )
    )
    db.add(
        MonitoringSchedulerState(
            id="default",
            is_running=True,
            worker_id="other-worker",
            lease_expires_at=now + timedelta(seconds=120),
            updated_at=now,
        )
    )
    db.commit()
    body = b"{}"
    try:
        duplicate = api.post(
            "/api/v1/internal/monitoring/run",
            content=body,
            headers=_signed_headers(event_id, body),
        )
        assert duplicate.status_code == 200
        assert duplicate.json()["status"] == "duplicate_in_progress"
        assert duplicate.json()["checked"] == 0
    finally:
        db.execute(delete(AwsMonitoringEvent).where(AwsMonitoringEvent.event_id == event_id))

    other_event = "evt-lease-held-001"
    try:
        res = api.post(
            "/api/v1/internal/monitoring/run",
            content=body,
            headers=_signed_headers(other_event, body),
        )
        assert res.status_code == 200
        assert res.json()["skipped_locked"] is True
    finally:
        db.execute(delete(AwsMonitoringEvent).where(AwsMonitoringEvent.event_id == other_event))


# ------------------------------------------------------------------ Lambda handler
def _set_lambda_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(
        "FOGMODE_BACKEND_MONITORING_URL",
        "https://fogmode.example.com/api/v1/internal/monitoring/run",
    )
    monkeypatch.setenv("FOGMODE_HMAC_SECRET", SECRET)
    monkeypatch.setenv("SNS_TOPIC_ARN", TOPIC_ARN)
    monkeypatch.setenv("AWS_REGION", "ap-south-1")


class FakeBackend:
    def __init__(self, monitoring_result: dict) -> None:
        self.monitoring_result = monitoring_result
        self.calls: list[dict] = []

    def post(self, url, body, headers, timeout):
        self.calls.append({"url": url, "body": body, "headers": headers, "timeout": timeout})
        if url.endswith("/notifications/delivery"):
            return 200, json.dumps(
                {"status": "acknowledged", "delivered": 1, "failed": 0, "ignored": 0}
            ).encode()
        return 200, json.dumps(self.monitoring_result).encode()


def test_lambda_handler_valid_event_publishes_outbox_batch_and_acks(monkeypatch):
    _set_lambda_env(monkeypatch)
    backend = FakeBackend(_backend_result())
    sns = FakeSnsClient()
    result = lambda_handler.handler(
        _event("evt-lambda-valid-1"),
        None,
        http_post=backend.post,
        sns_client=sns,
        secret_provider=lambda: SECRET,
    )
    assert result["status"] == "completed"
    assert result["ok"] is True
    assert result["checked"] == 1
    assert result["notifications_created"] == 1
    assert result["delivery_batch_count"] == 1
    assert result["sns"]["published"] == 1
    assert result["sns"]["failed"] == 0
    assert result["delivery_ack"]["delivered"] == 1

    assert len(backend.calls) == 2
    monitoring_call, ack_call = backend.calls
    assert monitoring_call["url"].endswith("/monitoring/run")
    assert ack_call["url"].endswith("/notifications/delivery")
    for call in backend.calls:
        headers = call["headers"]
        expected = build_internal_signature(
            SECRET,
            headers["X-FogMode-Timestamp"],
            "evt-lambda-valid-1",
            call["body"],
        )
        assert headers["X-FogMode-Signature"] == expected
        assert headers["X-FogMode-Event-Id"] == "evt-lambda-valid-1"

    assert len(sns.calls) == 1
    call = sns.calls[0]
    assert call["TopicArn"] == TOPIC_ARN
    message = json.loads(call["Message"])
    assert message["journey_reference"] == "journey-1"
    assert message["risk_level"] == "caution"
    assert "Transfer buffer" in message["reason"]
    assert message["timestamp"]
    assert "fogmode_notification_id" in call["MessageAttributes"]
    assert "@" not in call["Message"]


def test_lambda_handler_accepts_custom_fogmode_event_and_rejects_invalid_event(monkeypatch):
    _set_lambda_env(monkeypatch)
    backend = FakeBackend(_backend_result(with_batch=False))

    custom = {
        **_event("evt-custom-1"),
        "source": "fogmode.monitoring",
        "detail-type": "Fog Mode Monitoring Cycle",
        "detail": {"action": "run_monitoring"},
    }
    ok = lambda_handler.handler(
        custom,
        None,
        http_post=backend.post,
        sns_client=FakeSnsClient(),
        secret_provider=lambda: SECRET,
    )
    assert ok["status"] == "completed"
    assert ok["notifications_created"] == 0
    assert len(backend.calls) == 1

    invalid = lambda_handler.handler(
        {"source": "evil", "detail-type": "Scheduled Event", "id": "bad", "time": "bad"},
        None,
        http_post=backend.post,
        sns_client=FakeSnsClient(),
        secret_provider=lambda: SECRET,
    )
    assert invalid["status"] == "invalid_event"
    assert invalid["ok"] is False
    assert len(backend.calls) == 1


def test_lambda_handler_connection_failure_and_timeout_are_retryable(monkeypatch):
    _set_lambda_env(monkeypatch)

    def connection_failure(url, body, headers, timeout):
        raise urllib.error.URLError("connection refused")

    with pytest.raises(lambda_handler.RetryableInvocationError) as exc_info:
        lambda_handler.handler(
            _event("evt-conn-fail-1"),
            None,
            http_post=connection_failure,
            sns_client=FakeSnsClient(),
            secret_provider=lambda: SECRET,
        )
    assert exc_info.value.result["status"] == "backend_unreachable"
    assert exc_info.value.result["ok"] is False

    def timeout_failure(url, body, headers, timeout):
        raise TimeoutError("timed out")

    with pytest.raises(lambda_handler.RetryableInvocationError) as timeout_info:
        lambda_handler.handler(
            _event("evt-timeout-1"),
            None,
            http_post=timeout_failure,
            sns_client=FakeSnsClient(),
            secret_provider=lambda: SECRET,
        )
    assert timeout_info.value.result["status"] == "backend_timeout"


def test_lambda_handler_backend_5xx_is_retryable_and_4xx_is_not(monkeypatch):
    _set_lambda_env(monkeypatch)

    def http_503(url, body, headers, timeout):
        return 503, b"unavailable"

    with pytest.raises(lambda_handler.RetryableInvocationError) as exc_info:
        lambda_handler.handler(
            _event("evt-503"),
            None,
            http_post=http_503,
            sns_client=FakeSnsClient(),
            secret_provider=lambda: SECRET,
        )
    assert exc_info.value.result["status_code"] == 503

    def http_403(url, body, headers, timeout):
        return 403, b"forbidden"

    result = lambda_handler.handler(
        _event("evt-403"),
        None,
        http_post=http_403,
        sns_client=FakeSnsClient(),
        secret_provider=lambda: SECRET,
    )
    assert result["status"] == "backend_error"
    assert result["ok"] is False
    assert result["retryable"] is False


def test_lambda_handler_sns_failure_acks_failure_and_raises_retryable(monkeypatch):
    _set_lambda_env(monkeypatch)
    backend = FakeBackend(_backend_result())
    sns = FakeSnsClient(fail=True)
    with pytest.raises(lambda_handler.RetryableInvocationError) as exc_info:
        lambda_handler.handler(
            _event("evt-sns-fail-1"),
            None,
            http_post=backend.post,
            sns_client=sns,
            secret_provider=lambda: SECRET,
        )
    result = exc_info.value.result
    assert result["status"] == "sns_delivery_failed"
    assert result["ok"] is False
    assert result["retryable"] is True
    assert result["sns"]["published"] == 0
    assert result["sns"]["failed"] == 1
    assert result["delivery_ack"]["delivered"] == 1
    assert sns.attempts == 1
    ack_call = backend.calls[-1]
    assert ack_call["url"].endswith("/notifications/delivery")
    ack_payload = json.loads(ack_call["body"])
    assert ack_payload["results"][0]["status"] == "failed"
    assert ack_payload["results"][0]["error"] == "RuntimeError"


def test_lambda_signature_matches_backend_canonical_signature():
    body = b'{"event_id":"evt-match"}'
    assert lambda_handler.build_signature(SECRET, "1700000000", "evt-match", body) == (
        build_internal_signature(SECRET, "1700000000", "evt-match", body)
    )


# --------------------------------------------------------------- outbox behavior
def test_outbox_enqueue_is_configurable_and_deduplicated(db, monkeypatch):
    user = db.scalar(select(User))
    assert user is not None
    fields = _sns_notification_fields()
    monkeypatch.setattr(settings, "sns_outbox_enabled", False)
    disabled = NotificationService(db).create(user=user, journey=None, **fields)
    assert disabled is not None
    assert db.scalar(
        select(NotificationDeliveryOutbox).where(
            NotificationDeliveryOutbox.notification_id == disabled.id
        )
    ) is None

    fields["dedupe_key"] = f"aws-outbox-enabled:{time.time_ns()}"
    monkeypatch.setattr(settings, "sns_outbox_enabled", True)
    enabled = NotificationService(db).create(user=user, journey=None, **fields)
    duplicate = NotificationService(db).create(user=user, journey=None, **fields)
    try:
        assert enabled is not None
        assert duplicate is None
        rows = db.scalars(
            select(NotificationDeliveryOutbox).where(
                NotificationDeliveryOutbox.notification_id == enabled.id
            )
        ).all()
        assert len(rows) == 1
        assert rows[0].status == "pending"
        assert rows[0].attempt_count == 0
    finally:
        db.execute(delete(Notification).where(Notification.id.in_([disabled.id, enabled.id])))
        db.commit()


def test_outbox_claim_token_guards_delivery_and_stale_ack_is_ignored(db, monkeypatch):
    user = db.scalar(select(User))
    assert user is not None
    monkeypatch.setattr(settings, "sns_outbox_enabled", True)
    fields = _sns_notification_fields()
    notification = NotificationService(db).create(user=user, journey=None, **fields)
    assert notification is not None
    try:
        batch = claim_pending_deliveries(db, event_id="evt-claim-1")
        item = next(item for item in batch if item["notification_id"] == str(notification.id))
        token = item["claim_token"]
        wrong = acknowledge_delivery_results(
            db,
            [{"outbox_id": item["outbox_id"], "claim_token": "wrong", "status": "delivered"}],
        )
        assert wrong["ignored"] == 1

        row = db.scalar(
            select(NotificationDeliveryOutbox).where(
                NotificationDeliveryOutbox.notification_id == notification.id
            )
        )
        assert row is not None
        db.refresh(row)
        assert row.status == "processing"
        assert row.delivered_at is None
        assert row.attempt_count == 1

        first_ack = acknowledge_delivery_results(
            db,
            [
                {
                    "outbox_id": item["outbox_id"],
                    "claim_token": token,
                    "status": "delivered",
                    "sns_message_id": "msg-1",
                }
            ],
        )
        assert first_ack["delivered"] == 1
        second_ack = acknowledge_delivery_results(
            db, [{"outbox_id": item["outbox_id"], "claim_token": token, "status": "delivered"}]
        )
        assert second_ack["ignored"] == 1
        db.refresh(row)
        assert row.status == "delivered"
        assert row.delivered_at is not None
        assert row.sns_message_id == "msg-1"
        assert row.claim_token is None
    finally:
        db.execute(delete(Notification).where(Notification.id == notification.id))
        db.commit()


def test_outbox_expired_claim_recovery_blocks_stale_token(db, monkeypatch):
    user = db.scalar(select(User))
    assert user is not None
    monkeypatch.setattr(settings, "sns_outbox_enabled", True)
    fields = _sns_notification_fields()
    notification = NotificationService(db).create(user=user, journey=None, **fields)
    assert notification is not None
    try:
        first = claim_pending_deliveries(db, event_id="evt-expire-1")
        item1 = next(item for item in first if item["notification_id"] == str(notification.id))
        row = db.scalar(
            select(NotificationDeliveryOutbox).where(
                NotificationDeliveryOutbox.notification_id == notification.id
            )
        )
        assert row is not None
        row.claim_expires_at = datetime.now(UTC) - timedelta(seconds=1)
        db.commit()
        second = claim_pending_deliveries(db, event_id="evt-expire-2")
        item2 = next(item for item in second if item["notification_id"] == str(notification.id))
        assert item2["attempt"] == 2
        assert item2["claim_token"] != item1["claim_token"]

        stale = acknowledge_delivery_results(
            db,
            [
                {
                    "outbox_id": item1["outbox_id"],
                    "claim_token": item1["claim_token"],
                    "status": "delivered",
                }
            ],
        )
        assert stale["ignored"] == 1
        db.refresh(row)
        assert row.status == "processing"
        assert row.claim_token == item2["claim_token"]
        assert row.delivered_at is None

        delivered = acknowledge_delivery_results(
            db,
            [
                {
                    "outbox_id": item2["outbox_id"],
                    "claim_token": item2["claim_token"],
                    "status": "delivered",
                }
            ],
        )
        assert delivered["delivered"] == 1
        db.refresh(row)
        assert row.status == "delivered"
        assert row.attempt_count == 2
    finally:
        db.execute(delete(Notification).where(Notification.id == notification.id))
        db.commit()


def test_concurrent_outbox_claims_do_not_claim_same_notification(db, monkeypatch):
    user = db.scalar(select(User))
    assert user is not None
    monkeypatch.setattr(settings, "sns_outbox_enabled", True)
    fields = _sns_notification_fields()
    notification = NotificationService(db).create(user=user, journey=None, **fields)
    assert notification is not None
    db.commit()
    barrier = threading.Barrier(2)

    def worker() -> list[dict]:
        with SessionLocal() as session:
            barrier.wait()
            return claim_pending_deliveries(session, event_id="evt-concurrent-claim")

    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            batches = list(pool.map(lambda _: worker(), range(2)))
        claimed = [
            item
            for batch in batches
            for item in batch
            if item["notification_id"] == str(notification.id)
        ]
        assert len(claimed) == 1
        winner = claimed[0]
        acknowledge_delivery_results(
            db,
            [
                {
                    "outbox_id": winner["outbox_id"],
                    "claim_token": winner["claim_token"],
                    "status": "delivered",
                }
            ],
        )
    finally:
        db.execute(delete(Notification).where(Notification.id == notification.id))
        db.commit()


# ------------------------------------------------------- failure injection flow
def test_lambda_sns_failure_retry_same_event_delivers_outbox_notification(
    api, db, monkeypatch
):
    monkeypatch.setattr(settings, "internal_hmac_secret", SECRET)
    monkeypatch.setattr(settings, "sns_outbox_enabled", True)
    monkeypatch.setattr(settings, "sns_outbox_claim_lease_seconds", 60)
    _set_lambda_env(monkeypatch)

    now = datetime.now(UTC)
    journey = _create_monitored_journey(db, now=now, name="AWS Failure Injection Journey")
    leg1 = db.scalar(
        select(JourneyLeg).where(JourneyLeg.journey_id == journey.id, JourneyLeg.sequence == 0)
    )
    assert leg1 is not None
    db.add(
        TrainStatusSnapshot(
            train_id=leg1.train_id,
            service_date=leg1.service_date,
            captured_at=now,
            delay_minutes=75,
            status="delayed",
            confidence=0.9,
            data_source="simulated",
            is_live=False,
            stale_after_seconds=900,
            note="Failure injection test delay.",
        )
    )
    db.commit()
    event_id = "evt-failure-injection-001"
    event = _event(event_id)

    def bridge_http_post(url, body, headers, timeout):
        path = urllib.parse.urlparse(url).path
        response = api.post(path, content=body, headers=headers)
        return response.status_code, response.content

    sns = FakeSnsClient(fail=True)
    try:
        with pytest.raises(lambda_handler.RetryableInvocationError) as first_failure:
            lambda_handler.handler(
                event,
                None,
                http_post=bridge_http_post,
                sns_client=sns,
                secret_provider=lambda: SECRET,
            )
        assert first_failure.value.result["status"] == "sns_delivery_failed"
        assert first_failure.value.result["retryable"] is True

        db.expire_all()
        notifications = db.scalars(
            select(Notification).where(Notification.journey_id == journey.id)
        ).all()
        assert notifications
        outbox_rows = db.scalars(
            select(NotificationDeliveryOutbox).where(
                NotificationDeliveryOutbox.notification_id.in_(
                    [item.id for item in notifications]
                )
            )
        ).all()
        assert outbox_rows
        assert all(row.status == "failed" for row in outbox_rows)
        assert all(row.attempt_count == 1 for row in outbox_rows)
        assert all(row.last_error == "RuntimeError" for row in outbox_rows)
        assert all(row.delivered_at is None for row in outbox_rows)
        receipt = db.get(AwsMonitoringEvent, event_id)
        assert receipt is not None and receipt.status == "completed"
        notification_count = len(notifications)
        assert sns.attempts == notification_count

        # Retry with the same EventBridge event ID: duplicate cycle result, fresh outbox claim.
        sns.fail = False
        retry_result = lambda_handler.handler(
            event,
            None,
            http_post=bridge_http_post,
            sns_client=sns,
            secret_provider=lambda: SECRET,
        )
        assert retry_result["status"] == "completed"
        assert retry_result["duplicate"] is True
        assert retry_result["sns"]["published"] >= 1
        assert retry_result["delivery_ack"]["delivered"] >= 1
        assert retry_result["delivery_batch_count"] >= notification_count
        assert len(sns.calls) == retry_result["delivery_batch_count"]

        db.expire_all()
        assert (
            db.scalar(
                select(func.count(Notification.id)).where(Notification.journey_id == journey.id)
            )
            == notification_count
        )
        delivered_rows = db.scalars(
            select(NotificationDeliveryOutbox).where(
                NotificationDeliveryOutbox.notification_id.in_(
                    [item.id for item in notifications]
                )
            )
        ).all()
        assert all(row.status == "delivered" for row in delivered_rows)
        assert all(row.attempt_count == 2 for row in delivered_rows)
        assert all(row.delivered_at is not None for row in delivered_rows)
        assert all(row.last_error is None for row in delivered_rows)
        assert all(row.sns_message_id for row in delivered_rows)
        message = json.loads(sns.calls[0]["Message"])
        assert message["journey_reference"] == str(journey.id)
        assert message["risk_level"] in {"caution", "high_risk", "missed", "unknown"}
        assert message["reason"]
        assert message["timestamp"]
        assert "@" not in sns.calls[0]["Message"]
    finally:
        db.execute(delete(AwsMonitoringEvent).where(AwsMonitoringEvent.event_id == event_id))
        _cleanup_journey(db, journey)


def test_notification_delivery_configuration_validation():
    with pytest.raises(RuntimeError, match="SNS_OUTBOX_MAX_ATTEMPTS"):
        Settings(sns_outbox_max_attempts=0).validate_runtime()
    with pytest.raises(RuntimeError, match="SNS_OUTBOX_CLAIM_LEASE_SECONDS"):
        Settings(sns_outbox_claim_lease_seconds=1).validate_runtime()
    with pytest.raises(RuntimeError, match="SNS_OUTBOX_BATCH_LIMIT"):
        Settings(sns_outbox_batch_limit=0).validate_runtime()
    Settings(
        app_env="production",
        auth_secret_key="x" * 40,
        auth_cookie_secure=True,
        auth_allow_demo_fallback=False,
        sns_outbox_enabled=True,
    ).validate_runtime()


# --------------------------------------------------------------- quota behavior
def _schedule_json(number: str, from_code: str, to_code: str) -> dict:
    return {
        "success": True,
        "data": {
            "train": {
                "number": number,
                "name": f"Train {number}",
                "source": {"code": from_code, "name": from_code},
                "destination": {"code": to_code, "name": to_code},
            },
            "route": [
                {
                    "sequence": 1,
                    "station": {"code": from_code, "name": from_code},
                    "departure": "06:00",
                    "departureDay": 1,
                },
                {
                    "sequence": 2,
                    "station": {"code": to_code, "name": to_code},
                    "arrival": "09:00",
                    "arrivalDay": 1,
                },
            ],
        },
        "meta": {"traceId": f"aws-sched-{number}"},
    }


def _live_json(number: str, updated_at: datetime) -> dict:
    return {
        "success": True,
        "data": {
            "trainNumber": number,
            "status": "RUNNING",
            "delayMinutes": 0,
            "lastUpdatedAt": updated_at.isoformat(),
            "currentLocation": {"stationCode": "SBC"},
            "nextHalt": {"stationCode": "MAS"},
            "exceptions": [],
        },
        "meta": {"traceId": f"aws-live-{number}"},
    }


def test_monitoring_cycle_respects_quota_exhaustion_with_mocked_railradar(db):
    now = datetime(2026, 12, 29, 12, 0, tzinfo=UTC)
    journey = _create_monitored_journey(db, now=now, name="AWS Quota Exhaustion Journey")
    second = _create_monitored_journey(db, now=now, name="AWS Quota Exhaustion Journey 2")
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        number = request.url.path.split("/")[3]
        if request.url.path.endswith("/live"):
            return httpx.Response(200, json=_live_json(number, now))
        return httpx.Response(200, json=_schedule_json(number, "SBC", "MAS"))

    quota = RailRadarQuotaManager(monthly_limit=1, minute_limit=30)
    client = RailRadarClient(
        api_key="rr_mock_key",
        max_retries=0,
        quota_manager=quota,
        transport=httpx.MockTransport(handler),
    )
    provider = RailRadarProvider(db, client=client, quota_manager=quota, fallback_to_mock=False)
    service = TrainDataService(db, provider=provider)
    try:
        summary = run_monitoring_cycle(db, now=now, force=True, data_service=service)
        assert summary.stopped_quota is True
        assert summary.checked == 1
        assert len(calls) <= 1
        assert quota.snapshot(now=now)["monthly_exhausted"] is True
    finally:
        _cleanup_journey(db, journey)
        _cleanup_journey(db, second)
        db.execute(
            delete(TrainStatusSnapshot).where(
                TrainStatusSnapshot.service_date == now.astimezone(IST).date()
            )
        )
        db.commit()


def test_dedicated_demo_topic_rejects_other_and_missing_recipients(monkeypatch):
    _set_lambda_env(monkeypatch)
    monkeypatch.setenv("SNS_DEMO_RECIPIENT_ID", "demo-user")
    sns = FakeSnsClient()
    batch = [
        dict(_delivery_item("one"), recipient_id="demo-user"),
        dict(_delivery_item("two"), recipient_id="other"),
        _delivery_item("three"),
    ]
    result = lambda_handler._deliver_batch(batch, sns_client=sns)
    assert result["published"] == 1 and result["failed"] == 2
    assert len(sns.calls) == 1
    body = sns.calls[0]["Message"]
    assert "simulated" in body and "Transfer buffer" in body
    assert "demo-user" not in body and "journey-1" not in body
