"""
Scheduled poller Lambda — every 15 minutes via EventBridge.

Loads active trips → providers → snapshot → Strands/Bedrock agent (fallback safe)
→ notify family only on first estimate or 30+ min ETA shift.
"""

from __future__ import annotations

import logging
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

from agent.runner import decision_to_trip_updates, run_trip_agent
from app.models import StationVisibilityReading, StatusSnapshot
from app.notifications import publish_family_alert
from app.repo import get_repository
from providers.train_status import estimate_delay_minutes, get_train_status_provider
from providers.visibility import get_visibility_provider

load_dotenv(Path(__file__).resolve().parents[1] / ".env")

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

NOTIFY_SHIFT_MIN = 30


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _should_notify(last_notified_eta: int | None, new_eta: int) -> bool:
    """First estimate, or ETA shifted by 30+ minutes since last family notify."""
    if last_notified_eta is None:
        return True
    return abs(new_eta - last_notified_eta) >= NOTIFY_SHIFT_MIN


def process_active_trips(*, owner_id: str | None = None) -> dict[str, Any]:
    """
    Poll active trips. When owner_id is set (on-demand UI poll), only that
    user's trips are processed so demos stay fast.
    """
    repo = get_repository()
    train_provider = get_train_status_provider()
    visibility_provider = get_visibility_provider()

    trips = repo.list_active_trips()
    if owner_id is not None:
        trips = [t for t in trips if t.owner_id == owner_id]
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

        history = repo.list_snapshots(trip.trip_id)
        decision, source = run_trip_agent(trip, snapshot, history)

        # Prefer agent estimate on the stored snapshot fields for the UI
        snapshot = snapshot.model_copy(
            update={
                "estimated_delay_min": decision.estimated_delay_min,
                "agent_source": source,
            }
        )
        # Re-save enriched snapshot (same id — overwrite in Dynamo; append duplicate in memory is ok for hackathon)
        # For in-memory, replace last snapshot instead of duplicating
        snaps = repo.list_snapshots(trip.trip_id)
        if snaps and hasattr(repo, "snapshots"):
            repo.snapshots[trip.trip_id][-1] = snapshot  # type: ignore[attr-defined]
        else:
            repo.save_snapshot(snapshot)

        updates = decision_to_trip_updates(decision)
        notified = False
        if _should_notify(trip.last_notified_eta, decision.estimated_delay_min):
            publish_family_alert(
                subject=f"FogLine ETA — train {trip.train_number}",
                message=f"Trip {trip.trip_id}\n\n{decision.message_to_family}",
            )
            updates["last_notified_eta"] = decision.estimated_delay_min
            updates["last_message_to_family"] = decision.message_to_family
            notified = True

        repo.update_trip(trip.trip_id, **updates)

        results.append(
            {
                "trip_id": trip.trip_id,
                "poll_index": poll_index,
                "train_delay_min": train.delay_min,
                "estimated_delay_min": decision.estimated_delay_min,
                "agent_source": source,
                "notified": notified,
                "leave_for_station_at": decision.leave_for_station_at,
                "scenario": train.scenario,
            }
        )
        logger.info(
            "snapshot trip=%s poll=%s delay=%s estimated=%s source=%s notified=%s",
            trip.trip_id,
            poll_index,
            train.delay_min,
            decision.estimated_delay_min,
            source,
            notified,
        )

    try:
        visibility_provider.close()
    except Exception:  # noqa: BLE001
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
