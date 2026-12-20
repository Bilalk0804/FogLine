"""User persistence — in-memory or DynamoDB."""

from __future__ import annotations

import os
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Protocol

import boto3
from botocore.exceptions import ClientError


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _use_local_store() -> bool:
    return os.getenv("USE_LOCAL_STORE", "1").strip() in {"1", "true", "True", "yes"}


@dataclass
class UserRecord:
    user_id: str
    email: str
    password_hash: str
    created_at: str


class UserRepository(Protocol):
    def create_user(self, email: str, password_hash: str) -> UserRecord: ...

    def get_by_email(self, email: str) -> UserRecord | None: ...


class InMemoryUserRepository:
    def __init__(self) -> None:
        self._by_email: dict[str, UserRecord] = {}

    def create_user(self, email: str, password_hash: str) -> UserRecord:
        key = email.strip().lower()
        if key in self._by_email:
            raise ValueError("email already registered")
        user = UserRecord(
            user_id=str(uuid.uuid4()),
            email=key,
            password_hash=password_hash,
            created_at=_utcnow().isoformat(),
        )
        self._by_email[key] = user
        return user

    def get_by_email(self, email: str) -> UserRecord | None:
        return self._by_email.get(email.strip().lower())


class DynamoUserRepository:
    def __init__(self) -> None:
        region = os.getenv("AWS_REGION") or os.getenv("AWS_DEFAULT_REGION") or "ap-south-1"
        table_name = os.environ["USERS_TABLE"]
        self.table = boto3.resource("dynamodb", region_name=region).Table(table_name)

    def create_user(self, email: str, password_hash: str) -> UserRecord:
        key = email.strip().lower()
        existing = self.get_by_email(key)
        if existing is not None:
            raise ValueError("email already registered")
        user = UserRecord(
            user_id=str(uuid.uuid4()),
            email=key,
            password_hash=password_hash,
            created_at=_utcnow().isoformat(),
        )
        try:
            self.table.put_item(
                Item={
                    "email": user.email,
                    "user_id": user.user_id,
                    "password_hash": user.password_hash,
                    "created_at": user.created_at,
                },
                ConditionExpression="attribute_not_exists(email)",
            )
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
                raise ValueError("email already registered") from exc
            raise
        return user

    def get_by_email(self, email: str) -> UserRecord | None:
        resp = self.table.get_item(Key={"email": email.strip().lower()})
        item = resp.get("Item")
        if not item:
            return None
        return UserRecord(
            user_id=item["user_id"],
            email=item["email"],
            password_hash=item["password_hash"],
            created_at=item.get("created_at", ""),
        )


_LOCAL_USERS: InMemoryUserRepository | None = None


def get_user_repository() -> UserRepository:
    global _LOCAL_USERS
    if _use_local_store():
        if _LOCAL_USERS is None:
            _LOCAL_USERS = InMemoryUserRepository()
        return _LOCAL_USERS
    return DynamoUserRepository()


def reset_local_users() -> InMemoryUserRepository:
    global _LOCAL_USERS
    _LOCAL_USERS = InMemoryUserRepository()
    return _LOCAL_USERS
