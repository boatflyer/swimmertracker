from __future__ import annotations

import hashlib
import hmac
import logging
from datetime import UTC, datetime
from typing import Any

from werkzeug.security import check_password_hash

from shared.constants import (
    PARENT_SHARE_SCOPES,
    PARENT_SHARE_SCOPE_RESULTS_PAGE,
    PARENT_SHARE_SCOPE_SPREADSHEET,
    PARENT_SHARE_SCOPE_SPREADSHEET_GROUP,
)


logger = logging.getLogger(__name__)


def hash_share_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def is_expired(iso_timestamp: str | None) -> bool:
    if not iso_timestamp:
        return True
    return datetime.fromisoformat(iso_timestamp) <= datetime.now(UTC)


def is_share_link_active(row: dict[str, Any]) -> bool:
    if row.get("revoked_at"):
        return False
    if is_expired(row.get("expires_at")):
        return False
    return True


def can_activate_share_link(row: dict[str, Any]) -> bool:
    if not is_share_link_active(row):
        return False
    max_uses = row.get("max_uses")
    if max_uses is not None and int(row.get("use_count") or 0) >= int(max_uses):
        return False
    return True


def normalize_parent_share_scope(scope: str | None) -> str:
    value = (scope or "").strip()
    if value in PARENT_SHARE_SCOPES:
        return value
    return PARENT_SHARE_SCOPE_RESULTS_PAGE


def parent_share_scope_label(scope: str | None) -> str:
    mapping = {
        PARENT_SHARE_SCOPE_RESULTS_PAGE: "Results Page",
        PARENT_SHARE_SCOPE_SPREADSHEET: "Spreadsheet App",
        PARENT_SHARE_SCOPE_SPREADSHEET_GROUP: "Spreadsheet Group",
    }
    return mapping.get(normalize_parent_share_scope(scope), "Results Page")


def share_link_landing_path(row: dict[str, Any]) -> str:
    scope = normalize_parent_share_scope(row.get("share_scope"))
    if scope in {PARENT_SHARE_SCOPE_SPREADSHEET, PARENT_SHARE_SCOPE_SPREADSHEET_GROUP}:
        return "/spreadsheet"
    return "/"


def build_parent_permissions(row: dict[str, Any]) -> dict[str, Any]:
    allowed_season_id_raw = row.get("allowed_season_id")
    allowed_season_id = int(allowed_season_id_raw) if allowed_season_id_raw is not None else None
    return {
        "share_link_id": int(row["share_link_id"]),
        "scope": normalize_parent_share_scope(row.get("share_scope")),
        "allowed_season_id": allowed_season_id,
        "allowed_gender": row.get("allowed_gender") or "",
        "allowed_age_group": row.get("allowed_age_group") or "",
    }


def is_safe_next_path(value: str | None) -> bool:
    if not value:
        return False
    return value.startswith("/") and not value.startswith("//")


def verify_coach_credentials(
    email: str,
    password: str,
    *,
    coach_login_email: str,
    coach_login_password_hash: str,
) -> bool:
    if not coach_login_password_hash:
        return False
    try:
        return hmac.compare_digest(email.strip().lower(), coach_login_email) and check_password_hash(
            coach_login_password_hash,
            password,
        )
    except ValueError:
        logger.warning("Invalid COACH_LOGIN_PASSWORD_HASH format")
        return False


def verify_coach_password_hash(password_hash: str, password: str) -> bool:
    if not password_hash:
        return False
    try:
        return check_password_hash(password_hash, password)
    except ValueError:
        logger.warning("Invalid coach account password hash format")
        return False
