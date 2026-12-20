"""Pydantic models for trips and status snapshots."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator


class FamilyContact(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    phone: str | None = Field(default=None, max_length=20)
    email: EmailStr | None = None

    @model_validator(mode="after")
    def require_one_channel(self) -> FamilyContact:
        if not self.phone and not self.email:
            raise ValueError("family_contact needs at least phone or email")
        return self


class TripCreate(BaseModel):
    train_number: str = Field(min_length=1, max_length=10)
    journey_date: date
    boarding_station: str = Field(min_length=2, max_length=6)
    destination_station: str = Field(min_length=2, max_length=6)
    family_contact: FamilyContact

    @field_validator("boarding_station", "destination_station")
    @classmethod
    def upper_station(cls, value: str) -> str:
        return value.strip().upper()

    @field_validator("train_number")
    @classmethod
    def strip_train(cls, value: str) -> str:
        return value.strip()

    @model_validator(mode="after")
    def stations_differ(self) -> TripCreate:
        if self.boarding_station == self.destination_station:
            raise ValueError("boarding and destination must differ")
        return self


class Trip(TripCreate):
    trip_id: str
    owner_id: str = "legacy"  # pre-auth rows may omit this
    status: Literal["active", "completed", "cancelled"] = "active"
    created_at: datetime
    updated_at: datetime
    # Stage 2 — agent / notification state
    last_notified_eta: int | None = None
    last_message_to_family: str | None = None
    last_message_to_traveller: str | None = None
    leave_for_station_at: str | None = None
    agent_confidence: float | None = None
    last_estimated_delay_min: int | None = None
    sns_subscribe_note: str | None = None


class StationVisibilityReading(BaseModel):
    station_code: str
    name: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    visibility_m: float | None = None
    observed_at: str | None = None


class StatusSnapshot(BaseModel):
    snapshot_id: str
    trip_id: str
    recorded_at: datetime
    train_delay_min: int
    estimated_delay_min: int
    current_station: str | None = None
    train_status: str
    eta_destination: str | None = None
    visibility_by_station: list[StationVisibilityReading] = Field(default_factory=list)
    scenario: str | None = None
    poll_index: int = 0
    agent_source: str | None = None  # bedrock | fallback


class TripWithStatus(BaseModel):
    trip: Trip
    latest_status: StatusSnapshot | None = None
