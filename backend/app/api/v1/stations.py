from __future__ import annotations

from fastapi import APIRouter, Query
from sqlalchemy import or_, select

from app.api.deps import DbSession
from app.models import Station
from app.schemas.station import StationListOut, StationOut

router = APIRouter(prefix="/stations", tags=["stations"])


@router.get("", response_model=StationListOut)
def list_stations(db: DbSession, limit: int = Query(default=100, ge=1, le=500)) -> dict:
    stations = db.scalars(select(Station).order_by(Station.name).limit(limit)).all()
    return {
        "items": [StationOut.model_validate(station) for station in stations],
        "total": len(stations),
    }


@router.get("/search", response_model=StationListOut)
def search_stations(
    db: DbSession,
    q: str = Query(default="", max_length=100),
    limit: int = Query(default=20, ge=1, le=50),
) -> dict:
    query = select(Station)
    if q.strip():
        pattern = f"%{q.strip()}%"
        query = query.where(
            or_(
                Station.code.ilike(pattern),
                Station.name.ilike(pattern),
                Station.city.ilike(pattern),
            )
        )
    stations = db.scalars(query.order_by(Station.name).limit(limit)).all()
    return {
        "items": [StationOut.model_validate(station) for station in stations],
        "total": len(stations),
    }
