"""
Scheduled poller Lambda — every 15 minutes via EventBridge.

Stage 1: load active trips → train status + visibility → save snapshot.
Stage 2 TODO: hand snapshot history to the Strands agent for leave-time /
family ETA notifications.
"""

from __future__ import annotations

import logging
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

from app.models import StationVisibilityReading, StatusSnapshot
from app.repo import get_repository
from providers.train_status import estimate_delay_minutes, get_train_status_provider
from providers.visibility import get_visibility_provider

load_dotenv(Path(__file__).resolve().parents[1] / ".env")

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def process_active_trips() -> dict[str, Any]:
    repo = get_repository()
    train_provider = get_train_status_provider()
    visibility_provider = get_visibility_provider()

    trips = repo.list_active_trips()
    results: list[dict[str, Any]] = []

    for trip in trips:
        poll_index = repo.snapshot_count(trip.trip_id)
        train = train_provider.get_status(
            trip.train_number,
            trip.journey_date,
            trip.boarding_station,
            trip.destination_station,
            poll_index=poll_index,
        )
        route_vis = visibility_provider.get_route_visibility(
            trip.boarding_station,
            trip.destination_station,
        )
        visibility_rows = [
            StationVisibilityReading(
                station_code=v.station_code,
                name=v.name,
                latitude=v.latitude,
                longitude=v.longitude,
                visibility_m=v.visibility_m,
                observed_at=v.observed_at,
            )
            for v in route_vis
        ]
        vis_dicts = [row.model_dump() for row in visibility_rows]
        estimated = estimate_delay_minutes(train.delay_min, vis_dicts)

        snapshot = StatusSnapshot(
            snapshot_id=f"{_utcnow().strftime('%Y%m%dT%H%M%S')}-{uuid.uuid4().hex[:8]}",
            trip_id=trip.trip_id,
            recorded_at=_utcnow(),
            train_delay_min=train.delay_min,
            estimated_delay_min=estimated,
            current_station=train.current_station,
            train_status=train.status_text,
            eta_destination=train.eta_destination,
            visibility_by_station=visibility_rows,
            scenario=train.scenario,
            poll_index=poll_index,
        )
        repo.save_snapshot(snapshot)

        # ------------------------------------------------------------------
        # TODO(Stage 2): Agent hook
        # history = repo.list_snapshots(trip.trip_id)
        # agent.run(
        #     trip=trip,
        #     latest=snapshot,
        #     history=history,
        #     tools=[get_train_status, get_visibility, notify_family],
        # )
        # ------------------------------------------------------------------

        results.append(
            {
                "trip_id": trip.trip_id,
                "poll_index": poll_index,
                "train_delay_min": train.delay_min,
                "estimated_delay_min": estimated,
                "scenario": train.scenario,
            }
        )
        logger.info(
            "snapshot trip=%s poll=%s delay=%s estimated=%s",
            trip.trip_id,
            poll_index,
            train.delay_min,
            estimated,
        )

    try:
        visibility_provider.close()
    except Exception:  # noqa: BLE001 — best-effort cleanup
        pass

    return {
        "processed": len(results),
        "use_local_store": os.getenv("USE_LOCAL_STORE", "1"),
        "results": results,
    }


def handler(event: dict | None = None, context: Any = None) -> dict[str, Any]:
    """Lambda entrypoint for EventBridge schedule."""
    logger.info("poller start event_keys=%s", list((event or {}).keys()))
    return process_active_trips()


if __name__ == "__main__":
    print(process_active_trips())
