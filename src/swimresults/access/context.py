from datetime import datetime
from typing import Any
from flask import Response, current_app, jsonify, request, session, url_for
from swimresults.platform.request_db import current_tenant
from swimresults.shared.constants import AGE_GROUPS, NATIONAL_AGE_GROUPS
from swimresults.shared.web_security import is_valid_csrf_request

scope_age_groups = tuple(dict.fromkeys((*AGE_GROUPS, *NATIONAL_AGE_GROUPS)))


def is_valid_csrf() -> bool:
    return is_valid_csrf_request(
        enabled=bool(current_app.config.get("CSRF_ENABLED", True))
    )


def format_datetime_label(value: str | None) -> str:
    if not value:
        return "—"
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return str(value)
    return parsed.strftime("%b %d, %Y · %H:%M %Z").strip() + (" (timezone unspecified)" if parsed.tzinfo is None else "")


def forbidden_response() -> Response | tuple[Response, int]:
    if "/api/" in request.path:
        return jsonify(
            {"error": "Your account does not have permission to use this feature."}
        ), 403
    return Response(
        "Your account does not have permission to use this feature. Ask a club administrator if you need access.",
        status=403,
    )


def session_matches_current_tenant() -> bool:
    return session.get("tenant_slug") == current_tenant().slug


def is_family_preview() -> bool:
    return session.get("auth_role") in {"coach", "admin"} and isinstance(session.get("family_preview"), dict)


def effective_auth_role() -> str:
    return "parent" if is_family_preview() else str(session.get("auth_role") or "")


def is_admin_session() -> bool:
    # Global owner sessions span every club and do not need a tenant slug.
    return effective_auth_role() == "admin"


def is_owner_session() -> bool:
    return is_admin_session() and session.get("admin_account_role") == "owner"


def is_any_owner_session() -> bool:
    return is_owner_session() or (
        effective_auth_role() == "coach"
        and session_matches_current_tenant()
        and str(session.get("coach_account_role") or "") == "owner"
    )


def is_coach_session() -> bool:
    # Owners implicitly have coach-level access on every club so they
    # can use the existing coach UI to inspect any tenant's data.
    if is_admin_session():
        return True
    return effective_auth_role() == "coach" and session_matches_current_tenant()


def is_club_admin_session() -> bool:
    return (
        effective_auth_role() == "coach"
        and session_matches_current_tenant()
        and str(session.get("coach_account_role") or "coach") in {"admin", "owner"}
    )


def get_coach_scope_permissions() -> dict[str, Any] | None:
    if effective_auth_role() != "coach" or not session_matches_current_tenant():
        return None
    if str(session.get("coach_account_role") or "coach") != "coach":
        return None
    gender = str(session.get("coach_scope_gender") or "").strip().upper()
    age_group = str(session.get("coach_scope_age_group") or "").strip()
    if gender not in {"", "M", "F"}:
        gender = ""
    if age_group and age_group not in scope_age_groups:
        age_group = ""
    return {
        "can_view": bool(session.get("coach_scope_can_view", True)),
        "can_share": bool(session.get("coach_scope_can_share", True)),
        "can_upload": bool(session.get("coach_scope_can_upload", True)),
        "can_manage_meets": bool(session.get("coach_scope_can_manage_meets", True)),
        "allowed_gender": gender,
        "allowed_age_group": age_group,
    }


def club_slug_for_email(email: str) -> str | None:
    cleaned = email.strip().lower()
    if "@" not in cleaned:
        return None
    domain = cleaned.rsplit("@", 1)[-1]
    tenant = current_tenant()
    if domain in tenant.coach_email_domains:
        return tenant.slug
    registry = current_app.config.get("TENANT_REGISTRY")
    return next((club.slug for club in registry.all() if domain in club.coach_email_domains), None) if registry else None


def tenant_domain_rules_label() -> str:
    domains = sorted(current_tenant().coach_email_domains)
    return ", ".join(f"@{item}" for item in domains)


def club_url_path(endpoint: str, **values: Any) -> str:
    club_prefix = f"/club/{current_tenant().slug}"
    path = url_for(endpoint, **values)
    duplicate_prefix = f"{club_prefix}{club_prefix}/"
    while path.startswith(duplicate_prefix):
        path = f"{club_prefix}/{path[len(duplicate_prefix) :]}"
    if not path.startswith(f"{club_prefix}/"):
        path = f"{club_prefix}{path}"
    return path


def external_club_url(endpoint: str, **values: Any) -> str:
    return f"{request.host_url.rstrip('/')}{club_url_path(endpoint, **values)}"
