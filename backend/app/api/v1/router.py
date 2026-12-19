from __future__ import annotations

from fastapi import APIRouter

from app.api.v1 import (
    admin,
    auth,
    boarding,
    companion,
    connections,
    dashboard,
    health,
    internal,
    journeys,
    monitoring,
    notifications,
    profiles,
    rescue,
    simulation,
    stations,
    trains,
)
from app.api.v1 import settings as settings_routes

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(admin.router)
api_router.include_router(stations.router)
api_router.include_router(trains.router)
api_router.include_router(journeys.router)
api_router.include_router(profiles.router)
api_router.include_router(monitoring.router)
api_router.include_router(internal.router)
api_router.include_router(connections.router)
api_router.include_router(rescue.router)
api_router.include_router(boarding.router)
api_router.include_router(companion.router)
api_router.include_router(notifications.router)
api_router.include_router(dashboard.router)
api_router.include_router(settings_routes.router)
api_router.include_router(simulation.router)
