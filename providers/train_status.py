"""Train running-status providers (interface + mock + future real API)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import date
from typing import Literal, Protocol

Scenario = Literal["on_time", "heavy_fog", "worsening"]


@dataclass(frozen=True)
class TrainStatus:
    train_number: str
    journey_date: str
    delay_min: int
    current_station: str | None
    status_text: str
    eta_destination: str | None
    scenario: str | None = None


class TrainStatusProvider(Protocol):
    def get_status(
        self,
        train_number: str,
        journey_date: date | str,
        boarding_station: str,
        destination_station: str,
        *,
        poll_index: int = 0,
    ) -> TrainStatus: ...


class MockTrainStatusProvider:
    """
    Scenario-based mock for demo videos.

    Set MOCK_SCENARIO=on_time | heavy_fog | worsening
    `worsening` grows delay with poll_index so each poller run looks worse.
    """

    def __init__(self, scenario: str | None = None) -> None:
        raw = (scenario or os.getenv("MOCK_SCENARIO", "on_time")).strip().lower()
        if raw not in {"on_time", "heavy_fog", "worsening"}:
            raw = "on_time"
        self.scenario: Scenario = raw  # type: ignore[assignment]

    def get_status(
        self,
        train_number: str,
        journey_date: date | str,
        boarding_station: str,
        destination_station: str,
        *,
        poll_index: int = 0,
    ) -> TrainStatus:
        journey = (
            journey_date.isoformat()
            if isinstance(journey_date, date)
            else str(journey_date)
        )
        boarding = boarding_station.upper()
        destination = destination_station.upper()

        if self.scenario == "on_time":
            delay = 0
            status = "Running on time"
            current = boarding
        elif self.scenario == "heavy_fog":
            delay = 95
            status = "Delayed due to dense fog"
            current = boarding
        else:  # worsening — builds across polls for the demo
            delay = min(10 + max(poll_index, 0) * 25, 180)
            if delay < 40:
                status = "Slight delay — fog forming on corridor"
            elif delay < 100:
                status = "Delay increasing — low visibility ahead"
            else:
                status = "Heavy delay — dense fog on route"
            current = boarding if poll_index < 2 else destination

        hours = 14 + delay // 60
        minutes = delay % 60
        eta = f"{hours:02d}:{minutes:02d}"

        return TrainStatus(
            train_number=str(train_number),
            journey_date=journey,
            delay_min=delay,
            current_station=current,
            status_text=status,
            eta_destination=eta,
            scenario=self.scenario,
        )


class HttpTrainStatusProvider:
    """
    Placeholder for a real third-party train API.

    Swap in by setting TRAIN_PROVIDER=http and TRAIN_API_KEY.
    Keep AviationStack / other modes behind the same interface later.
    """

    def __init__(self) -> None:
        self.api_key = os.getenv("TRAIN_API_KEY", "")
        self.base_url = os.getenv("TRAIN_API_BASE_URL", "")

    def get_status(
        self,
        train_number: str,
        journey_date: date | str,
        boarding_station: str,
        destination_station: str,
        *,
        poll_index: int = 0,
    ) -> TrainStatus:
        raise NotImplementedError(
            "HttpTrainStatusProvider is not wired yet. "
            "Use TRAIN_PROVIDER=mock for Stage 1."
        )


def get_train_status_provider() -> TrainStatusProvider:
    provider = os.getenv("TRAIN_PROVIDER", "mock").strip().lower()
    if provider == "http":
        return HttpTrainStatusProvider()
    return MockTrainStatusProvider()


def estimate_delay_minutes(
    train_delay_min: int,
    visibility_by_station: list[dict],
) -> int:
    """
    Simple heuristic for Stage 1 / Stage 2 agent history.

    Adds fog padding when any station along the route has poor visibility.
    """
    extra = 0
    for row in visibility_by_station:
        vis = row.get("visibility_m")
        if vis is None:
            continue
        if vis < 200:
            extra = max(extra, 45)
        elif vis < 500:
            extra = max(extra, 25)
        elif vis < 1000:
            extra = max(extra, 10)
    return int(train_delay_min + extra)
