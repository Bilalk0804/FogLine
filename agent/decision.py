"""Structured agent output for FogLine trip guidance."""

from __future__ import annotations

from pydantic import BaseModel, Field


class AgentDecision(BaseModel):
    """Decision the poller stores / optionally notifies from."""

    estimated_delay_min: int = Field(
        ge=0,
        description="Best estimate of train delay in minutes including fog impact",
    )
    leave_for_station_at: str = Field(
        description="ISO-8601 local time (Asia/Kolkata) when the traveller should leave for the station",
    )
    confidence: float = Field(
        ge=0.0,
        le=1.0,
        description="Confidence in the estimate from 0 to 1",
    )
    should_notify: bool = Field(
        description="Whether family should be notified about a meaningful ETA change",
    )
    message_to_family: str = Field(
        description="Short SMS/email-ready update for the family contact",
    )
    message_to_traveller: str = Field(
        description="Short guidance for the traveller (leave time + fog context)",
    )
