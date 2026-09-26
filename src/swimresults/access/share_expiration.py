from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta


@dataclass(frozen=True)
class ShareExpirationOption:
    key: str
    label: str
    hours: int | None


SHARE_EXPIRATION_OPTIONS = (
    ShareExpirationOption("never", "Never", None),
    ShareExpirationOption("24h", "24 hours", 24),
    ShareExpirationOption("7d", "7 days", 24 * 7),
    ShareExpirationOption("30d", "30 days", 24 * 30),
)
DEFAULT_SHARE_EXPIRATION = "never"
_HOURS_BY_OPTION = {option.key: option.hours for option in SHARE_EXPIRATION_OPTIONS}


def share_expiration(
    now: datetime, *, option: str, custom_hours: str = ""
) -> tuple[str | None, int | None]:
    if custom_hours:
        try:
            hours = int(custom_hours)
        except ValueError as exc:
            raise ValueError("Expiration hours must be a positive integer.") from exc
        if hours <= 0:
            raise ValueError("Expiration hours must be a positive integer.")
        return (now + timedelta(hours=hours)).isoformat(), hours

    if option not in _HOURS_BY_OPTION:
        raise ValueError("Choose a valid expiration.")
    hours = _HOURS_BY_OPTION[option]
    if hours is None:
        return None, None
    return (now + timedelta(hours=hours)).isoformat(), hours


def share_expiration_label(value: str | None, formatter) -> str:
    return "Never" if value is None else formatter(value)
