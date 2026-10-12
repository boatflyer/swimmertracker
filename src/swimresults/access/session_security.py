from __future__ import annotations

from collections.abc import Collection, MutableMapping
from typing import Any


def apply_coach_account_to_session(
    session_data: MutableMapping[str, Any],
    account: dict[str, Any] | None,
    *,
    age_groups: Collection[str],
) -> bool:
    if account is None:
        return False
    is_active = bool(account.get("is_active"))
    if not is_active and not account.get("email_verified_at"):
        return False

    session_data["auth_revision"] = int(account.get("auth_revision", 0))
    session_data["coach_account_id"] = int(account["coach_account_id"])
    session_data["coach_email"] = str(account.get("email") or "").strip().lower()
    session_data["tenant_slug"] = str(account.get("club_slug") or "").strip().lower()
    if not is_active:
        session_data["coach_account_role"] = "coach"
        session_data["coach_scope_can_view"] = True
        session_data["coach_scope_can_share"] = False
        session_data["coach_scope_can_upload"] = False
        session_data["coach_scope_can_manage_meets"] = False
        session_data["coach_scope_gender"] = ""
        session_data["coach_scope_age_group"] = ""
        return True

    role = str(account.get("role") or "coach").strip().lower()
    session_data["coach_account_role"] = (
        role if role in {"coach", "admin", "owner"} else "coach"
    )
    session_data["coach_scope_can_view"] = bool(account.get("scope_can_view", 1))
    session_data["coach_scope_can_share"] = bool(account.get("scope_can_share", 1))
    session_data["coach_scope_can_upload"] = bool(account.get("scope_can_upload", 1))
    session_data["coach_scope_can_manage_meets"] = bool(
        account.get("scope_can_manage_meets", 1)
    )
    gender = str(account.get("scope_gender") or "").strip().upper()
    age_group = str(account.get("scope_age_group") or "").strip()
    session_data["coach_scope_gender"] = gender if gender in {"", "M", "F"} else ""
    session_data["coach_scope_age_group"] = age_group if age_group in age_groups else ""
    return True


def apply_database_owner_to_session(
    session_data: MutableMapping[str, Any],
    account: dict[str, Any] | None,
) -> bool:
    if account is None or not bool(account.get("is_active")):
        return False
    role = str(account.get("role") or "").strip().lower()
    if role != "owner":
        return False
    session_data["auth_revision"] = int(account.get("auth_revision", 0))
    session_data["coach_account_id"] = int(account["coach_account_id"])
    session_data["admin_email"] = str(account.get("email") or "").strip().lower()
    session_data["admin_account_role"] = role
    session_data["admin_auth_source"] = "database"
    return True


def apply_file_admin_to_session(
    session_data: MutableMapping[str, Any],
    *,
    allowed_emails: Collection[str],
) -> bool:
    email = str(session_data.get("admin_email") or "").strip().lower()
    normalized = {str(item).strip().lower() for item in allowed_emails}
    if not email or email not in normalized:
        return False
    session_data["admin_account_role"] = "owner"
    session_data["admin_auth_source"] = "file"
    return True
