"""Visibility forecasts via Open-Meteo (free, no API key)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Protocol

import httpx

from providers.stations import get_station, resolve_route_stations


@dataclass(frozen=True)
class StationVisibility:
    station_code: str
    name: str
    latitude: float
    longitude: float
    visibility_m: float | None
    observed_at: str | None


class VisibilityProvider(Protocol):
    def get_visibility(self, station_code: str) -> StationVisibility: ...

    def get_route_visibility(
        self, boarding: str, destination: str
    ) -> list[StationVisibility]: ...


class OpenMeteoVisibilityProvider:
    """Fetches hourly visibility (meters) from Open-Meteo Forecast API."""

    def __init__(
        self,
        base_url: str | None = None,
        client: httpx.Client | None = None,
    ) -> None:
        self.base_url = (
            base_url
            or os.getenv("OPEN_METEO_BASE_URL", "https://api.open-meteo.com/v1/forecast")
        )
        self._client = client
        self._owns_client = client is None

    def _http(self) -> httpx.Client:
        if self._client is None:
            self._client = httpx.Client(timeout=20.0)
        return self._client

    def close(self) -> None:
        if self._owns_client and self._client is not None:
            self._client.close()
            self._client = None

    def get_visibility(self, station_code: str) -> StationVisibility:
        station = get_station(station_code)
        params = {
            "latitude": station["lat"],
            "longitude": station["lon"],
            "hourly": "visibility",
            "forecast_hours": 24,
            "timezone": "Asia/Kolkata",
        }
        response = self._http().get(self.base_url, params=params)
        response.raise_for_status()
        payload = response.json()

        hourly = payload.get("hourly") or {}
        times: list[str] = hourly.get("time") or []
        values: list[float | None] = hourly.get("visibility") or []

        visibility_m: float | None = None
        observed_at: str | None = None
        if times and values:
            # Prefer the hour closest to now (Asia/Kolkata wall clock in ISO without tz)
            now = datetime.now(timezone.utc).astimezone()
            best_idx = 0
            best_delta = None
            for idx, t in enumerate(times):
                try:
                    parsed = datetime.fromisoformat(t)
                except ValueError:
                    continue
                if parsed.tzinfo is None:
                    # Treat as local IST naive for comparison against local now
                    delta = abs((parsed.replace(tzinfo=now.tzinfo) - now).total_seconds())
                else:
                    delta = abs((parsed - now).total_seconds())
                if best_delta is None or delta < best_delta:
                    best_delta = delta
                    best_idx = idx
            visibility_m = values[best_idx]
            observed_at = times[best_idx]

        return StationVisibility(
            station_code=station["code"],
            name=station["name"],
            latitude=float(station["lat"]),
            longitude=float(station["lon"]),
            visibility_m=float(visibility_m) if visibility_m is not None else None,
            observed_at=observed_at,
        )

    def get_route_visibility(
        self, boarding: str, destination: str
    ) -> list[StationVisibility]:
        return [
            self.get_visibility(s["code"])
            for s in resolve_route_stations(boarding, destination)
        ]


def get_visibility_provider() -> OpenMeteoVisibilityProvider:
    return OpenMeteoVisibilityProvider()
