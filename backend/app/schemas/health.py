from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel


class HealthOut(BaseModel):
    status: str
    service: str
    version: str
    environment: str
    database: str
    timestamp: datetime
    train_data_provider: str
    train_data_mode: str
    notice: str
