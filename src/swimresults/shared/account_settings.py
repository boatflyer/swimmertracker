from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Mapping, Any

EMAIL_CHANGE_LIFETIME = timedelta(hours=24)


@dataclass(frozen=True)
class EmailChange:
    account_id: int
    new_email: str
    expires_at: datetime

    @classmethod
    def from_row(cls, row: Mapping[str, Any] | None, *, now: datetime | None = None) -> EmailChange | None:
        if not row or row.get("consumed_at") or row["auth_revision"] != row["current_revision"]:
            return None
        try:
            expires = datetime.fromisoformat(row["expires_at"])
            if expires <= (now or datetime.now(UTC)):
                return None
        except (TypeError, ValueError):
            return None
        if not row["is_active"] and not row["email_verified_at"]:
            return None
        return cls(int(row["coach_account_id"]), str(row["new_email"]), expires)
