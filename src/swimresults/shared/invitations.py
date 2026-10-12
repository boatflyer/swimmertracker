from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Any, Mapping

INVITATION_LIFETIME = timedelta(days=7)


class InvitationStatus(StrEnum):
    PENDING = "Pending"
    ACCEPTED = "Accepted"
    CANCELLED = "Cancelled"
    EXPIRED = "Expired"
    FAILED = "Not sent"


def invitation_status(row: Mapping[str, Any], *, now: datetime | None = None) -> InvitationStatus:
    now = now or datetime.now(UTC)
    if row.get("accepted_at"):
        return InvitationStatus.ACCEPTED
    if row.get("delivery_failed_at"):
        return InvitationStatus.FAILED
    if row.get("cancelled_at"):
        return InvitationStatus.CANCELLED
    if datetime.fromisoformat(row["expires_at"]) <= now:
        return InvitationStatus.EXPIRED
    return InvitationStatus.PENDING
