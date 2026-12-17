"""SNS email alerts for family contacts (India SMS / DLT skipped)."""

from __future__ import annotations

import logging
import os
from typing import Any

import boto3

logger = logging.getLogger(__name__)


def _region() -> str:
    return os.getenv("AWS_REGION") or os.getenv("AWS_DEFAULT_REGION") or "ap-south-1"


def _topic_arn() -> str | None:
    arn = (os.getenv("SNS_TOPIC_ARN") or "").strip()
    return arn or None


def subscribe_family_email(email: str) -> dict[str, Any]:
    """
    Subscribe a family email to the alerts topic.

    AWS sends a confirmation email; the contact must click Confirm subscription
    before they receive FogLine ETA updates.
    """
    topic = _topic_arn()
    if not topic:
        note = (
            "SNS_TOPIC_ARN not set — skipped subscribe. "
            "Family must confirm the SNS subscription email after deploy."
        )
        logger.info(note)
        return {"status": "skipped", "note": note}

    client = boto3.client("sns", region_name=_region())
    resp = client.subscribe(
        TopicArn=topic,
        Protocol="email",
        Endpoint=email,
        ReturnSubscriptionArn=True,
    )
    sub_arn = resp.get("SubscriptionArn", "pending confirmation")
    note = (
        f"Subscribed {email} ({sub_arn}). "
        "They must confirm the AWS SNS email before alerts arrive."
    )
    logger.info(note)
    return {"status": "pending_confirmation", "subscription_arn": sub_arn, "note": note}


def publish_family_alert(subject: str, message: str) -> dict[str, Any]:
    """Publish an email notification via SNS (email protocol subscribers only)."""
    topic = _topic_arn()
    if not topic:
        logger.info("SNS publish skipped (no topic): %s — %s", subject, message[:120])
        return {"status": "skipped", "note": "SNS_TOPIC_ARN not set"}

    client = boto3.client("sns", region_name=_region())
    resp = client.publish(TopicArn=topic, Subject=subject[:100], Message=message)
    return {"status": "published", "message_id": resp.get("MessageId")}
