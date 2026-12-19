"""Train data provider interface.

Any future live integration (a rail API, aggregator, or partner feed) must
implement this interface. The risk engine and API layer depend only on these
methods, so swapping providers never requires changing risk logic.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import date, datetime

from app.services.train_data.types import (
    ProviderHealth,
    RunningStatus,
    StationInfo,
    Timetable,
    TransferEstimate,
)


class TrainDataProvider(ABC):
    name: str
    data_source: str
    is_live: bool

    @abstractmethod
    def health(self) -> ProviderHealth:
        """Report provider health, data source and last-known data timestamp."""

    @abstractmethod
    def get_station(self, code: str) -> StationInfo | None:
        """Return a station by code."""

    @abstractmethod
    def search_stations(self, query: str, limit: int = 20) -> list[StationInfo]:
        """Search stations by code, name, or city."""

    @abstractmethod
    def get_timetable(self, train_number: str, service_date: date) -> Timetable | None:
        """Return a timetable for a train on a service date, if it runs."""

    @abstractmethod
    def search_services(
        self,
        origin_code: str,
        destination_code: str,
        *,
        earliest_departure: datetime,
        latest_departure: datetime,
        exclude_train_numbers: set[str] | None = None,
        limit: int = 10,
    ) -> list[Timetable]:
        """Find services departing origin and arriving destination in a window."""

    @abstractmethod
    def get_running_status(
        self, train_number: str, service_date: date, *, now: datetime | None = None
    ) -> RunningStatus | None:
        """Return the latest running status for a train/service date."""

    @abstractmethod
    def get_transfer_estimate(
        self,
        station_code: str,
        from_platform: str | None,
        to_platform: str | None,
    ) -> TransferEstimate:
        """Estimate platform-to-platform transfer time.

        Implementations must return ``minutes=None`` when no defensible estimate
        exists. They must never substitute zero for missing information.
        """
