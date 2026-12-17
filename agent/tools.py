"""Strands tools for FogLine: train status, visibility, family notify."""

from __future__ import annotations

import logging

from strands import tool

from app.notifications import publish_family_alert
from providers.train_status import get_train_status_provider
from providers.visibility import get_visibility_provider

logger = logging.getLogger(__name__)


@tool
def get_train_status(
    train_number: str,
    journey_date: str,
    boarding_station: str,
    destination_station: str,
    poll_index: int = 0,
) -> dict:
    """
    Fetch live (or mock) train running status and delay minutes.

    Args:
        train_number: Indian Railways train number
        journey_date: Journey date as YYYY-MM-DD
        boarding_station: Station code where traveller boards
        destination_station: Station code for destination
        poll_index: How many polls already ran (used by mock worsening scenario)
    """
    provider = get_train_status_provider()
    status = provider.get_status(
        train_number,
        journey_date,
        boarding_station,
        destination_station,
        poll_index=poll_index,
    )
    return {
        "train_number": status.train_number,
        "journey_date": status.journey_date,
        "delay_min": status.delay_min,
        "current_station": status.current_station,
        "status_text": status.status_text,
        "eta_destination": status.eta_destination,
        "scenario": status.scenario,
    }


@tool
def get_visibility(boarding_station: str, destination_station: str) -> list[dict]:
    """
    Fetch visibility (meters) along the corridor between boarding and destination.

    Args:
        boarding_station: Boarding station code
        destination_station: Destination station code
    """
    provider = get_visibility_provider()
    try:
        rows = provider.get_route_visibility(boarding_station, destination_station)
        return [
            {
                "station_code": r.station_code,
                "name": r.name,
                "visibility_m": r.visibility_m,
                "observed_at": r.observed_at,
                "latitude": r.latitude,
                "longitude": r.longitude,
            }
            for r in rows
        ]
    finally:
        try:
            provider.close()
        except Exception:  # noqa: BLE001
            pass


@tool
def notify_family(trip_id: str, message: str) -> dict:
    """
    Send an email alert to the family contact via SNS.

    India SMS is not used (DLT registration required). The family email must
    already be subscribed and confirmed on the SNS topic.

    Args:
        trip_id: FogLine trip id (included in the email subject/body)
        message: Short update for the family
    """
    subject = f"FogLine update — trip {trip_id[:8]}"
    body = f"FogLine trip {trip_id}\n\n{message}"
    result = publish_family_alert(subject, body)
    logger.info("notify_family trip=%s result=%s", trip_id, result.get("status"))
    return result
