"""Fog Mode FastAPI application entry point."""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from sqlalchemy import text

from app.api.v1.router import api_router
from app.core.config import settings
from app.core.errors import register_exception_handlers
from app.core.logging import RequestContextMiddleware, configure_logging
from app.core.rate_limit import RateLimitMiddleware
from app.db.session import SessionLocal, engine

configure_logging(settings.log_level)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Fail fast only for connectivity logging; the API still starts and reports
    # database degradation through /health.
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except Exception:
        import logging

        logging.getLogger("fogmode.startup").error(
            "database_unreachable_at_startup",
            extra={"database_url": settings.database_url.split("@")[-1]},
        )
    yield


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description=(
        "Fog Mode monitors train connections, explains connection risk, recommends "
        "feasible alternatives, and generates passenger alerts.\n\n"
        "**Data notice:** this build uses a clearly labelled local simulation provider. "
        "It does not serve live railway data."
    ),
    lifespan=lifespan,
    openapi_tags=[
        {"name": "health", "description": "Service and database health."},
        {"name": "stations", "description": "Station catalogue and search."},
        {"name": "trains", "description": "Timetables, running status and providers."},
        {"name": "journeys", "description": "Passenger journey management."},
        {"name": "connections", "description": "Connection risk analysis and alternatives."},
        {"name": "notifications", "description": "In-app notification center."},
        {"name": "dashboard", "description": "Passenger dashboard aggregation."},
        {"name": "settings", "description": "Demo passenger preferences."},
        {"name": "simulation", "description": "Local demonstration controls (non-production)."},
    ],
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(RequestContextMiddleware)
app.add_middleware(RateLimitMiddleware, requests_per_minute=settings.rate_limit_per_minute)

register_exception_handlers(app)
app.include_router(api_router, prefix=settings.api_v1_prefix)


@app.get("/", include_in_schema=False)
def root() -> RedirectResponse:
    return RedirectResponse(url="/docs")


@app.get("/api/v1/ready", include_in_schema=False)
def readiness() -> dict:
    """Lightweight readiness probe that verifies the DB connection."""
    with SessionLocal() as db:
        db.execute(text("SELECT 1"))
    return {"status": "ready"}
