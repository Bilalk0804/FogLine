"""Run the FogLine Strands agent (Bedrock) with rule-based fallback."""

from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timedelta, timezone
from typing import Any

from app.models import StatusSnapshot, Trip
from agent.decision import AgentDecision
from agent.tools import get_train_status, get_visibility, notify_family
from providers.train_status import estimate_delay_minutes

logger = logging.getLogger(__name__)

IST = timezone(timedelta(hours=5, minutes=30))
# Hackathon default: assume planned station arrival ~08:00 IST on journey date
_DEFAULT_BOARD_HOUR = 8
_STATION_BUFFER_MIN = 45


def _bedrock_model_id() -> str:
    return os.getenv("BEDROCK_MODEL_ID", "amazon.nova-lite-v1:0").strip()


def _region() -> str:
    return os.getenv("AWS_REGION") or os.getenv("AWS_DEFAULT_REGION") or "ap-south-1"


def compute_leave_for_station_at(journey_date, estimated_delay_min: int) -> str:
    """Leave later when the train is delayed (same buffer before adjusted board time)."""
    board = datetime(
        journey_date.year,
        journey_date.month,
        journey_date.day,
        _DEFAULT_BOARD_HOUR,
        0,
        tzinfo=IST,
    )
    leave = board - timedelta(minutes=_STATION_BUFFER_MIN) + timedelta(
        minutes=max(0, estimated_delay_min)
    )
    return leave.isoformat()


def rule_based_decision(
    trip: Trip,
    latest: StatusSnapshot,
    history: list[StatusSnapshot],
) -> AgentDecision:
    """Fallback when Bedrock is unavailable or errors."""
    vis = [v.model_dump() for v in latest.visibility_by_station]
    delay = estimate_delay_minutes(latest.train_delay_min, vis)
    leave_at = compute_leave_for_station_at(trip.journey_date, delay)

    last_notified = trip.last_notified_eta
    first = last_notified is None
    shifted = last_notified is not None and abs(delay - last_notified) >= 30
    should_notify = first or shifted

    worst_vis = None
    for v in latest.visibility_by_station:
        if v.visibility_m is not None:
            worst_vis = v.visibility_m if worst_vis is None else min(worst_vis, v.visibility_m)

    fog_bit = (
        f"Worst corridor visibility ~{int(worst_vis)} m."
        if worst_vis is not None
        else "Visibility data limited."
    )
    family = (
        f"Train {trip.train_number} toward {trip.destination_station}: "
        f"estimated delay {delay} min. {fog_bit}"
    )
    traveller = (
        f"Leave for the station around {leave_at} "
        f"(~{_STATION_BUFFER_MIN} min before adjusted board time). {fog_bit}"
    )
    return AgentDecision(
        estimated_delay_min=delay,
        leave_for_station_at=leave_at,
        confidence=0.55,
        should_notify=should_notify,
        message_to_family=family,
        message_to_traveller=traveller,
    )


def _build_prompt(trip: Trip, latest: StatusSnapshot, history: list[StatusSnapshot]) -> str:
    recent = history[-5:] if history else [latest]
    hist_payload = [
        {
            "recorded_at": s.recorded_at.isoformat(),
            "train_delay_min": s.train_delay_min,
            "estimated_delay_min": s.estimated_delay_min,
            "train_status": s.train_status,
            "poll_index": s.poll_index,
            "visibility_by_station": [
                {"station_code": v.station_code, "visibility_m": v.visibility_m}
                for v in s.visibility_by_station
            ],
        }
        for s in recent
    ]
    return f"""
You are FogLine, helping a traveller going home by train in North Indian winter fog.

Trip:
{json.dumps(trip.model_dump(mode="json"), default=str)}

Latest snapshot:
{json.dumps(latest.model_dump(mode="json"), default=str)}

Recent snapshot history (oldest→newest):
{json.dumps(hist_payload, default=str)}

Last notified ETA (estimated_delay_min), or null if never notified: {trip.last_notified_eta}

Tasks:
1. Optionally call get_train_status / get_visibility to double-check.
2. Produce a structured decision with estimated_delay_min, leave_for_station_at
   (ISO-8601 Asia/Kolkata), confidence 0-1, should_notify, message_to_family,
   message_to_traveller.
3. Set should_notify=true only on the first estimate or when estimated_delay_min
   changes by 30+ minutes vs last notified ETA.
4. You may call notify_family if should_notify is true; keep messages short.
5. Assume planned board time ~08:00 IST on journey_date; traveller needs ~45 min
   buffer to reach the station. If the train is delayed, leave later accordingly.
""".strip()


def run_trip_agent(
    trip: Trip,
    latest: StatusSnapshot,
    history: list[StatusSnapshot],
) -> tuple[AgentDecision, str]:
    """
    Returns (decision, source) where source is 'bedrock' or 'fallback'.
    Never raises — Bedrock failures fall back to rule-based estimates.
    """
    fallback = rule_based_decision(trip, latest, history)
    if os.getenv("FOGLINE_DISABLE_BEDROCK", "").strip() in {"1", "true", "True"}:
        return fallback, "fallback"

    try:
        from strands import Agent
        from strands.models import BedrockModel

        model = BedrockModel(
            model_id=_bedrock_model_id(),
            region_name=_region(),
            temperature=0.2,
        )
        agent = Agent(
            model=model,
            system_prompt=(
                "You are FogLine's delay-and-fog advisor. Be concise. "
                "Prefer tools when you need fresh data. Always return the structured decision."
            ),
            tools=[get_train_status, get_visibility, notify_family],
        )
        prompt = _build_prompt(trip, latest, history)
        result = agent(prompt, structured_output_model=AgentDecision)
        decision = result.structured_output
        if decision is None:
            logger.warning("Bedrock returned no structured_output; using fallback")
            return fallback, "fallback"
        return AgentDecision.model_validate(decision), "bedrock"
    except Exception as exc:  # noqa: BLE001 — never crash the poller
        logger.exception("Bedrock agent failed; using rule-based fallback: %s", exc)
        return fallback, "fallback"


def decision_to_trip_updates(decision: AgentDecision) -> dict[str, Any]:
    return {
        "leave_for_station_at": decision.leave_for_station_at,
        "agent_confidence": decision.confidence,
        "last_message_to_traveller": decision.message_to_traveller,
        "last_estimated_delay_min": decision.estimated_delay_min,
    }
