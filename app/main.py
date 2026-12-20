"""FogLine FastAPI app — local uvicorn + Lambda via Mangum."""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Annotated

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from mangum import Mangum

from app.auth import AuthUser, get_current_user, router as auth_router
from app.models import Trip, TripCreate, TripWithStatus
from app.notifications import subscribe_family_email
from app.repo import get_repository
from providers.stations import get_station

load_dotenv(Path(__file__).resolve().parents[1] / ".env")

logger = logging.getLogger(__name__)

app = FastAPI(title="FogLine", version="0.3.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(auth_router)


@app.get("/health")
def health() -> dict:
    return {
        "status": "ok",
        "service": "fogline",
        "version": "0.3.0",
        "use_local_store": os.getenv("USE_LOCAL_STORE", "1"),
        "mock_scenario": os.getenv("MOCK_SCENARIO", "on_time"),
        "bedrock_model_id": os.getenv("BEDROCK_MODEL_ID", "amazon.nova-lite-v1:0"),
        "auth": "jwt",
        "encryption": "fernet",
    }


@app.post("/trips", response_model=Trip, status_code=201)
def create_trip(
    payload: TripCreate,
    user: Annotated[AuthUser, Depends(get_current_user)],
) -> Trip:
    try:
        get_station(payload.boarding_station)
        get_station(payload.destination_station)
    except KeyError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    repo = get_repository()
    trip = repo.create_trip(payload, owner_id=user.user_id)

    note = None
    if payload.family_contact.email:
        try:
            sub = subscribe_family_email(str(payload.family_contact.email))
            note = sub.get("note")
        except Exception as exc:  # noqa: BLE001 — don't fail trip create
            logger.exception("SNS subscribe failed")
            note = (
                f"SNS subscribe failed ({exc}). "
                "Family must confirm the AWS subscription email once SNS is configured."
            )
    else:
        note = "No family email — SNS email alerts skipped (SMS/DLT not supported)."

    if note:
        updated = repo.update_trip(trip.trip_id, sns_subscribe_note=note)
        if updated:
            trip = updated

    return trip


@app.get("/trips/{trip_id}", response_model=TripWithStatus)
def get_trip(
    trip_id: str,
    user: Annotated[AuthUser, Depends(get_current_user)],
) -> TripWithStatus:
    repo = get_repository()
    trip = repo.get_trip(trip_id)
    if trip is None:
        raise HTTPException(status_code=404, detail="trip not found")
    if trip.owner_id != user.user_id:
        raise HTTPException(status_code=403, detail="forbidden")
    latest = repo.latest_snapshot(trip_id)
    return TripWithStatus(trip=trip, latest_status=latest)


@app.post("/poll")
def poll_now(user: Annotated[AuthUser, Depends(get_current_user)]) -> dict:
    """On-demand poll for the signed-in user's active trips (demo-friendly)."""
    from poller.handler import process_active_trips

    return process_active_trips(owner_id=user.user_id)


@app.post("/dev/poll")
def dev_poll() -> dict:
    """
    Same-process poller for local demos (shares in-memory store with uvicorn).
    Disabled unless USE_LOCAL_STORE=1.
    """
    if os.getenv("USE_LOCAL_STORE", "1").strip() not in {"1", "true", "True", "yes"}:
        raise HTTPException(
            status_code=403,
            detail="dev poll is local-only (requires USE_LOCAL_STORE=1)",
        )
    from poller.handler import process_active_trips

    return process_active_trips()


# HTTP API stage is "prod" — strip that prefix so FastAPI routes match.
handler = Mangum(app, api_gateway_base_path="/prod")
