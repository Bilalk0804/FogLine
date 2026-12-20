"""Trip / snapshot persistence — in-memory or DynamoDB."""

from __future__ import annotations

import os
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Protocol

import boto3
from boto3.dynamodb.conditions import Key

from app.models import StatusSnapshot, Trip, TripCreate


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _use_local_store() -> bool:
    return os.getenv("USE_LOCAL_STORE", "1").strip() in {"1", "true", "True", "yes"}


def _dynamo_safe(value: Any) -> Any:
    """Convert floats to Decimal so boto3 DynamoDB put_item accepts the item."""
    if isinstance(value, float):
        return Decimal(str(value))
    if isinstance(value, dict):
        return {k: _dynamo_safe(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_dynamo_safe(v) for v in value]
    return value


class TripRepository(Protocol):
    def create_trip(self, payload: TripCreate) -> Trip: ...

    def get_trip(self, trip_id: str) -> Trip | None: ...

    def update_trip(self, trip_id: str, **fields: Any) -> Trip | None: ...

    def list_active_trips(self) -> list[Trip]: ...

    def save_snapshot(self, snapshot: StatusSnapshot) -> StatusSnapshot: ...

    def latest_snapshot(self, trip_id: str) -> StatusSnapshot | None: ...

    def list_snapshots(self, trip_id: str) -> list[StatusSnapshot]: ...

    def snapshot_count(self, trip_id: str) -> int: ...


class InMemoryTripRepository:
    """Process-local store for uvicorn / pytest (USE_LOCAL_STORE=1)."""

    def __init__(self) -> None:
        self.trips: dict[str, Trip] = {}
        self.snapshots: dict[str, list[StatusSnapshot]] = {}

    def create_trip(self, payload: TripCreate) -> Trip:
        now = _utcnow()
        trip = Trip(
            trip_id=str(uuid.uuid4()),
            created_at=now,
            updated_at=now,
            status="active",
            **payload.model_dump(),
        )
        self.trips[trip.trip_id] = trip
        self.snapshots[trip.trip_id] = []
        return trip

    def get_trip(self, trip_id: str) -> Trip | None:
        return self.trips.get(trip_id)

    def update_trip(self, trip_id: str, **fields: Any) -> Trip | None:
        trip = self.trips.get(trip_id)
        if trip is None:
            return None
        data = trip.model_dump()
        data.update(fields)
        data["updated_at"] = _utcnow()
        updated = Trip.model_validate(data)
        self.trips[trip_id] = updated
        return updated

    def list_active_trips(self) -> list[Trip]:
        return [t for t in self.trips.values() if t.status == "active"]

    def save_snapshot(self, snapshot: StatusSnapshot) -> StatusSnapshot:
        self.snapshots.setdefault(snapshot.trip_id, []).append(snapshot)
        self.update_trip(snapshot.trip_id)
        return snapshot

    def latest_snapshot(self, trip_id: str) -> StatusSnapshot | None:
        rows = self.snapshots.get(trip_id) or []
        if not rows:
            return None
        return max(rows, key=lambda s: s.recorded_at)

    def list_snapshots(self, trip_id: str) -> list[StatusSnapshot]:
        rows = list(self.snapshots.get(trip_id) or [])
        return sorted(rows, key=lambda s: s.recorded_at)

    def snapshot_count(self, trip_id: str) -> int:
        return len(self.snapshots.get(trip_id) or [])


class DynamoTripRepository:
    """DynamoDB-backed store for Lambda / deployed env."""

    def __init__(self) -> None:
        region = os.getenv("AWS_REGION") or os.getenv("AWS_DEFAULT_REGION") or "ap-south-1"
        dynamodb = boto3.resource("dynamodb", region_name=region)
        self.trips_table = dynamodb.Table(os.environ["TRIPS_TABLE"])
        self.snapshots_table = dynamodb.Table(os.environ["SNAPSHOTS_TABLE"])

    def create_trip(self, payload: TripCreate) -> Trip:
        now = _utcnow()
        trip = Trip(
            trip_id=str(uuid.uuid4()),
            created_at=now,
            updated_at=now,
            status="active",
            **payload.model_dump(),
        )
        item = _dynamo_safe(trip.model_dump(mode="json"))
        self.trips_table.put_item(Item=item)
        return trip

    def get_trip(self, trip_id: str) -> Trip | None:
        resp = self.trips_table.get_item(Key={"trip_id": trip_id})
        item = resp.get("Item")
        return Trip.model_validate(item) if item else None

    def update_trip(self, trip_id: str, **fields: Any) -> Trip | None:
        trip = self.get_trip(trip_id)
        if trip is None:
            return None
        data = trip.model_dump(mode="json")
        data.update(fields)
        data["updated_at"] = _utcnow().isoformat()
        updated = Trip.model_validate(data)
        self.trips_table.put_item(Item=_dynamo_safe(updated.model_dump(mode="json")))
        return updated

    def list_active_trips(self) -> list[Trip]:
        resp = self.trips_table.scan(
            FilterExpression="#s = :active",
            ExpressionAttributeNames={"#s": "status"},
            ExpressionAttributeValues={":active": "active"},
        )
        return [Trip.model_validate(i) for i in resp.get("Items", [])]

    def save_snapshot(self, snapshot: StatusSnapshot) -> StatusSnapshot:
        item = _dynamo_safe(snapshot.model_dump(mode="json"))
        self.snapshots_table.put_item(Item=item)
        self.update_trip(snapshot.trip_id)
        return snapshot

    def latest_snapshot(self, trip_id: str) -> StatusSnapshot | None:
        rows = self.list_snapshots(trip_id)
        return rows[-1] if rows else None

    def list_snapshots(self, trip_id: str) -> list[StatusSnapshot]:
        resp = self.snapshots_table.query(
            KeyConditionExpression=Key("trip_id").eq(trip_id),
            ScanIndexForward=True,
        )
        return [StatusSnapshot.model_validate(i) for i in resp.get("Items", [])]

    def snapshot_count(self, trip_id: str) -> int:
        resp = self.snapshots_table.query(
            KeyConditionExpression=Key("trip_id").eq(trip_id),
            Select="COUNT",
        )
        return int(resp.get("Count") or 0)


_LOCAL_REPO: InMemoryTripRepository | None = None


def get_repository() -> TripRepository:
    global _LOCAL_REPO
    if _use_local_store():
        if _LOCAL_REPO is None:
            _LOCAL_REPO = InMemoryTripRepository()
        return _LOCAL_REPO
    return DynamoTripRepository()


def reset_local_repository() -> InMemoryTripRepository:
    """Test helper — clears the singleton in-memory store."""
    global _LOCAL_REPO
    _LOCAL_REPO = InMemoryTripRepository()
    return _LOCAL_REPO
