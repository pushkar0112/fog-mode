"""Shared pytest fixtures.

Tests run against the isolated PostgreSQL database declared by
TEST_DATABASE_URL (fogmode_test in the local compose setup).
"""

from __future__ import annotations

import os

# Must be set before importing application settings/engine.
os.environ["APP_ENV"] = "test"
os.environ["DATABASE_URL"] = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://fogmode:fogmode@localhost:5432/fogmode_test",
)
os.environ["RATE_LIMIT_PER_MINUTE"] = "100000"
os.environ["TRAIN_DATA_PROVIDER"] = "mock"
os.environ["MONITORING_SCHEDULER_ENABLED"] = "false"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.db.seed import seed  # noqa: E402
from app.db.session import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def prepared_database():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    seed()
    yield


@pytest.fixture(scope="session")
def client(prepared_database):
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(autouse=True)
def reset_railradar_quota_tables(prepared_database):
    from sqlalchemy import delete

    from app.models import (
        MonitoringSchedulerState,
        RailRadarCacheEntry,
        RailRadarQuotaMonth,
        RailRadarRequestLog,
        RateLimitBucket,
    )

    with SessionLocal() as session:
        session.execute(delete(RailRadarRequestLog))
        session.execute(delete(RailRadarQuotaMonth))
        session.execute(delete(RailRadarCacheEntry))
        session.execute(delete(MonitoringSchedulerState))
        session.execute(delete(RateLimitBucket))
        session.commit()


@pytest.fixture()
def db():
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def api(client):
    return client
