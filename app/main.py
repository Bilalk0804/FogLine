"""FogLine FastAPI app — local uvicorn + Lambda via Mangum."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from mangum import Mangum

from app.models import Trip, TripCreate, TripWithStatus
from app.repo import get_repository
from providers.stations import get_station

# Load .env for local dev (no-op / missing file is fine)
load_dotenv(Path(__file__).resolve().parents[1] / ".env")

app = FastAPI(title="FogLine", version="0.1.0")


@app.get("/health")
def health() -> dict:
    return {
        "status": "ok",
        "service": "fogline",
        "use_local_store": os.getenv("USE_LOCAL_STORE", "1"),
        "mock_scenario": os.getenv("MOCK_SCENARIO", "on_time"),
    }


@app.post("/trips", response_model=Trip, status_code=201)
def create_trip(payload: TripCreate) -> Trip:
    # Validate station codes early so Open-Meteo has coordinates later
    try:
        get_station(payload.boarding_station)
        get_station(payload.destination_station)
    except KeyError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    repo = get_repository()
    return repo.create_trip(payload)


@app.get("/trips/{trip_id}", response_model=TripWithStatus)
def get_trip(trip_id: str) -> TripWithStatus:
    repo = get_repository()
    trip = repo.get_trip(trip_id)
    if trip is None:
        raise HTTPException(status_code=404, detail="trip not found")
    latest = repo.latest_snapshot(trip_id)
    return TripWithStatus(trip=trip, latest_status=latest)


@app.post("/dev/poll")
def dev_poll() -> dict:
    """
    Same-process poller for local demos (shares in-memory store with uvicorn).
    Disabled unless USE_LOCAL_STORE is enabled.
    """
    if os.getenv("USE_LOCAL_STORE", "1").strip() not in {"1", "true", "True", "yes"}:
        raise HTTPException(status_code=403, detail="dev poll only when USE_LOCAL_STORE=1")
    from poller.handler import process_active_trips

    return process_active_trips()


# AWS Lambda entrypoint (API Gateway HTTP API)
handler = Mangum(app)
