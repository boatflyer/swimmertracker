from __future__ import annotations

import secrets
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Callable

from flask import Flask, Response, current_app, g, jsonify, redirect, render_template, request, session, url_for
from werkzeug.exceptions import HTTPException
from werkzeug.security import generate_password_hash
from werkzeug.utils import secure_filename

from auditlog.service import record_audit_event
from auth.admin_login import verify_password_with_optional_pepper
from auth.session_security import (
    apply_coach_account_to_session,
    apply_database_owner_to_session,
    apply_file_admin_to_session,
)
from auth.service import (
    MAX_AUTH_PASSWORD_LENGTH,
    is_bounded_auth_password,
    is_valid_auth_email,
)
from intake.roster_file import parse_roster_file
from infra.request_db import current_tenant, get_results_db
from shared.constants import SPREADSHEET_COURSE_OPTIONS
from shared.web_security import get_or_create_csrf_token, is_valid_csrf_request, request_json_object
from swimmers.roster_import import import_roster_profiles


def register_auth_routes(
    app: Flask,
    *,
    age_groups: tuple[str, ...],
    parent_share_scope_results_page: str,
    parent_share_scope_spreadsheet: str,
    parent_share_scope_spreadsheet_group: str,
    share_link_default_hours: int,
    share_link_default_label: str,
    fetch_share_link_by_id_fn: Callable[[Any, int], dict[str, Any] | None],
    fetch_share_link_by_token_hash_fn: Callable[[Any, str], dict[str, Any] | None],
    is_share_link_active_fn: Callable[[dict[str, Any]], bool],
    can_activate_share_link_fn: Callable[[dict[str, Any]], bool],
    build_parent_permissions_fn: Callable[[dict[str, Any]], dict[str, Any]],
    verify_coach_password_hash_fn: Callable[[str, str], bool],
    verify_admin_credentials_fn: Callable[[str, str], bool],
    fetch_coach_account_by_id_fn: Callable[[Any, int], dict[str, Any] | None],
    list_coach_accounts_fn: Callable[[Any], list[dict[str, Any]]],
    list_coach_accounts_by_club_fn: Callable[..., list[dict[str, Any]]],
    set_coach_account_active_fn: Callable[..., None],
    set_coach_account_role_fn: Callable[..., None],
    set_coach_account_scope_fn: Callable[..., None],
    delete_coach_account_fn: Callable[..., None],
    upsert_owner_account_fn: Callable[..., int],
    list_groups_fn: Callable[[Any], list[dict[str, Any]]],
    fetch_group_fn: Callable[[Any, int], dict[str, Any] | None],
    fetch_group_member_ids_fn: Callable[[Any, int], set[int]],
    create_group_fn: Callable[..., int],
    update_group_fn: Callable[..., None],
    delete_group_fn: Callable[..., None],
    replace_group_members_fn: Callable[..., None],
    admin_login_file_emails_fn: Callable[[], list[str]],
    admin_login_password_hash_fn: Callable[[str], str | None],
    fetch_coach_account_by_email_fn: Callable[..., dict[str, Any] | None],
    create_coach_account_fn: Callable[..., int],
    create_email_verification_token_fn: Callable[..., int],
    consume_email_verification_token_fn: Callable[..., dict[str, Any] | None],
    mark_coach_email_verified_fn: Callable[..., None],
    create_password_reset_token_fn: Callable[..., int],
    fetch_password_reset_token_fn: Callable[..., dict[str, Any] | None],
    reset_password_with_token_fn: Callable[..., dict[str, Any] | None],
    send_verification_email_fn: Callable[..., bool],
    send_password_reset_email_fn: Callable[..., bool],
    coach_email_domain_map: dict[str, str],
    is_safe_next_path_fn: Callable[[str | None], bool],
    hash_share_token_fn: Callable[[str], str],
    share_link_landing_path_fn: Callable[[dict[str, Any]], str],
    normalize_parent_share_scope_fn: Callable[[str | None], str],
    parent_share_scope_label_fn: Callable[[str | None], str],
    is_expired_fn: Callable[[str | None], bool],
    available_seasons_fn: Callable[[Any], list[dict[str, Any]]],
    parent_group_swimmer_names_fn: Callable[..., list[str]],
    increment_share_link_usage_fn: Callable[..., None],
    create_share_link_fn: Callable[..., None],
    list_share_links_fn: Callable[[Any], list[dict[str, Any]]],
    revoke_share_link_fn: Callable[..., None],
    limiter: Any | None = None,
    login_rate_limit: str = "10/minute",
    signup_rate_limit: str = "5/hour",
    email_verification_rate_limit: str = "30/hour",
    password_reset_rate_limit: str = "5/hour",
    password_reset_token_rate_limit: str = "20/hour",
    share_access_rate_limit: str = "20/minute",
    csrf_enabled: bool = True,
) -> None:
    public_endpoints = {
        "index", "login", "signup", "verify_email", "forgot_password", "reset_password",
        "logout", "share_access", "health", "static", "admin_login", "robots_txt",
    }
    club_optional_endpoints = {
        "index", "health", "static", "logout", "admin_login", "admin_dashboard", "robots_txt",
        "admin_coaches", "admin_coach_approve", "admin_coach_revoke", "admin_coach_promote",
        "admin_club_new", "admin_club_create", "admin_club_edit", "admin_club_update", "admin_club_delete", "admin_diagnostics",
    }
    admin_only_endpoints = {
        "admin_dashboard", "admin_coaches",
        "admin_coach_approve", "admin_coach_revoke", "admin_coach_promote",
        "admin_club_new", "admin_club_create", "admin_club_edit", "admin_club_update", "admin_club_delete", "admin_diagnostics",
    }
    manager_endpoints = {
        "club_manage",
        "club_manage_approve",
        "club_manage_deny",
        "club_manage_set_role",
        "club_manage_remove",
        "club_manage_set_scope",
        "club_manage_roster_import",
        "club_manage_export",
        "club_manage_groups_list",
        "club_manage_group_create",
        "club_manage_group_update",
        "club_manage_group_delete",
        "club_manage_group_members",
        "club_manage_group_members_set",
    }
    coach_only_endpoints = {"hy3_upload", "hy3_import", "share_links", "share_link_revoke", "api_share_links_create"}
    scoped_view_endpoints = {
        "index",
        "results_page",
        "swimmers",
        "swimmer_detail",
        "swimmer_analysis",
        "spreadsheet",
        "spreadsheet_options",
        "spreadsheet_data",
        "relays",
        "relays_data",
        "national_standards",
        "help",
    }
    scoped_share_endpoints = {"share_links", "share_link_revoke", "api_share_links_create"}
    scoped_upload_endpoints = {"hy3_upload", "hy3_upload_confirm", "hy3_upload_review", "hy3_import", "test_sandbox"}
    scoped_meet_endpoints = {
        "planned_meets",
        "planned_meet_create",
        "planned_meet_detail",
        "planned_meet_update",
        "planned_meet_delete",
        "planned_meet_groups_update",
        "planned_meet_attendance_update",
        "planned_meet_attendee_add",
    }
    parent_results_endpoints = {"index", "results_page", "swimmers", "swimmer_detail", "swimmer_analysis", "national_standards", "help"}
    parent_spreadsheet_endpoints = {"spreadsheet", "spreadsheet_options", "spreadsheet_data", "national_standards", "help"}

    def _limit(limit_value: str, *, methods: list[str] | None = None) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
        if limiter is None:
            return lambda func: func
        return limiter.limit(limit_value, methods=methods)

    def is_valid_csrf() -> bool:
        return is_valid_csrf_request(enabled=csrf_enabled)

    def format_datetime_label(value: str | None) -> str:
        if not value:
            return "—"
        try:
            parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except ValueError:
            return str(value)
        return f"{parsed:%H:%M} {parsed:%b} {parsed.day}"

    def unauthorized_response() -> Response | tuple[Response, int]:
        if request.path.startswith("/api/"):
            return jsonify({"error": "Authentication required"}), 401
        next_target = request.full_path if request.query_string else request.path
        return redirect(url_for("login", next=next_target))

    def forbidden_response() -> Response | tuple[Response, int]:
        if request.path.startswith("/api/"):
            return jsonify({"error": "Your account does not have permission to use this feature."}), 403
        return Response("Your account does not have permission to use this feature. Ask a club administrator if you need access.", status=403)

    def club_specific_url_required_response() -> Response | tuple[Response, int]:
        if request.path.startswith("/api/"):
            return jsonify({"error": "Club-specific URL required"}), 404
        return redirect(url_for("index"))

    def has_explicit_club_slug() -> bool:
        return bool(request.environ.get("swimresults.club_slug"))

    def session_matches_current_tenant() -> bool:
        return session.get("tenant_slug") == current_tenant().slug

    def is_admin_session() -> bool:
        # Global owner sessions span every club and do not need a tenant slug.
        return session.get("auth_role") == "admin"

    def is_owner_session() -> bool:
        return is_admin_session() and session.get("admin_account_role") == "owner"

    def is_coach_session() -> bool:
        # Owners implicitly have coach-level access on every club so they
        # can use the existing coach UI to inspect any tenant's data.
        if is_admin_session():
            return True
        return session.get("auth_role") == "coach" and session_matches_current_tenant()

    def is_club_admin_session() -> bool:
        return (
            session.get("auth_role") == "coach"
            and session_matches_current_tenant()
            and str(session.get("coach_account_role") or "coach") in {"admin", "owner"}
        )

    def get_coach_scope_permissions() -> dict[str, Any] | None:
        if session.get("auth_role") != "coach" or not session_matches_current_tenant():
            return None
        if str(session.get("coach_account_role") or "coach") != "coach":
            return None
        gender = str(session.get("coach_scope_gender") or "").strip().upper()
        age_group = str(session.get("coach_scope_age_group") or "").strip()
        if gender not in {"", "M", "F"}:
            gender = ""
        if age_group and age_group not in age_groups:
            age_group = ""
        return {
            "can_view": bool(session.get("coach_scope_can_view", True)),
            "can_share": bool(session.get("coach_scope_can_share", True)),
            "can_upload": bool(session.get("coach_scope_can_upload", True)),
            "can_manage_meets": bool(session.get("coach_scope_can_manage_meets", True)),
            "allowed_gender": gender,
            "allowed_age_group": age_group,
        }

    def coach_scope_allows_endpoint(endpoint: str, scope: dict[str, Any]) -> bool:
        if endpoint in scoped_share_endpoints:
            return bool(scope.get("can_share"))
        if endpoint in scoped_upload_endpoints:
            return bool(scope.get("can_upload"))
        if endpoint in scoped_meet_endpoints:
            return bool(scope.get("can_manage_meets"))
        if endpoint in scoped_view_endpoints:
            return bool(scope.get("can_view"))
        return True

    def parent_scope_allows_endpoint(permissions: dict[str, Any], endpoint: str) -> bool:
        scope = permissions["scope"]
        if scope == parent_share_scope_results_page:
            return endpoint in parent_results_endpoints
        if scope in {parent_share_scope_spreadsheet, parent_share_scope_spreadsheet_group}:
            return endpoint in parent_spreadsheet_endpoints
        return False

    def get_parent_session_permissions() -> dict[str, Any] | None:
        if session.get("auth_role") != "parent":
            return None
        if not session_matches_current_tenant():
            return None
        share_link_id = session.get("share_link_id")
        if not isinstance(share_link_id, int):
            return None
        row = fetch_share_link_by_id_fn(get_results_db(), share_link_id)
        if row is None:
            return None
        if not is_share_link_active_fn(row):
            return None
        return build_parent_permissions_fn(row)

    @app.context_processor
    def auth_context() -> dict[str, Any]:
        # Resolve tenant defensively so error pages (e.g. 404 for an
        # unknown /club/<slug>/...) can still render base.html instead of
        # recursing through current_tenant() → abort(404).
        try:
            tenant = current_tenant()
        except HTTPException:
            return {
                "auth_role": "",
                "is_coach": False,
                "is_parent": False,
                "show_nav": False,
                "coach_email": "",
                "current_club_name": "Swimresults",
                "current_club_short_name": "Swim",
                "csrf_token": get_or_create_csrf_token(),
                "parent_share_scope": "",
                "parent_group_swimmer_names": [],
                "parent_group_swimmer_more_count": 0,
            }

        raw_role = session.get("auth_role")
        if raw_role == "admin":
            role = "admin"
        elif raw_role and session.get("tenant_slug") == tenant.slug:
            role = raw_role
        else:
            role = ""
        parent_group_swimmer_names: list[str] = []
        parent_group_swimmer_more_count = 0
        if role == "parent" and session.get("parent_share_scope") == parent_share_scope_spreadsheet_group:
            allowed_season_id = session.get("parent_allowed_season_id")
            allowed_gender = str(session.get("parent_allowed_gender") or "")
            allowed_age_group = str(session.get("parent_allowed_age_group") or "")
            if isinstance(allowed_season_id, int) and allowed_gender in {"M", "F"} and allowed_age_group:
                names = parent_group_swimmer_names_fn(
                    get_results_db(),
                    season_id=allowed_season_id,
                    gender=allowed_gender,
                    age_group=allowed_age_group,
                )
                parent_group_swimmer_names = names[:3]
                parent_group_swimmer_more_count = max(0, len(names) - len(parent_group_swimmer_names))
        admin_account_role = str(session.get("admin_account_role") or "")
        coach_account_role = str(session.get("coach_account_role") or "")
        is_owner = role == "admin" and admin_account_role == "owner"
        is_club_admin = role == "admin" or (role == "coach" and coach_account_role in {"admin", "owner"})
        coach_scope = get_coach_scope_permissions() or {}
        registry = current_app.config.get("TENANT_REGISTRY")
        admin_navigation_clubs = []
        if role == "admin" and registry is not None:
            admin_navigation_clubs = [
                {
                    "name": navigation_tenant.display_name,
                    "slug": navigation_tenant.slug,
                    "results_url": f"/club/{navigation_tenant.slug}/team-results/swimmers",
                }
                for navigation_tenant in registry.all()
            ]
        return {
            "auth_role": role,
            "is_coach": role in {"coach", "admin"},
            "is_admin": role == "admin",
            "is_owner": is_owner,
            "is_club_admin": is_club_admin,
            "coach_can_manage_meets": is_club_admin or bool(coach_scope.get("can_manage_meets", True)),
            "is_parent": role == "parent",
            "show_nav": role in {"coach", "admin", "parent"},
            "coach_email": session.get("coach_email", ""),
            "admin_email": session.get("admin_email", ""),
            "current_club_name": tenant.display_name,
            "current_club_short_name": tenant.slug.upper(),
            "csrf_token": get_or_create_csrf_token(),
            "parent_share_scope": session.get("parent_share_scope", ""),
            "parent_group_swimmer_names": parent_group_swimmer_names,
            "parent_group_swimmer_more_count": parent_group_swimmer_more_count,
            "coach_scope": coach_scope,
            "admin_navigation_clubs": admin_navigation_clubs,
        }

    def club_slug_for_email(email: str) -> str | None:
        cleaned = email.strip().lower()
        if "@" not in cleaned:
            return None
        domain = cleaned.rsplit("@", 1)[-1]
        mapping = current_app.config.get("COACH_EMAIL_DOMAIN_MAP") or coach_email_domain_map
        return mapping.get(domain)

    def domain_rules_label() -> str:
        mapping = current_app.config.get("COACH_EMAIL_DOMAIN_MAP") or coach_email_domain_map
        domains = sorted(mapping.keys())
        return ", ".join(f"@{item}" for item in domains)

    def club_url_path(endpoint: str, **values: Any) -> str:
        club_prefix = f"/club/{current_tenant().slug}"
        path = url_for(endpoint, **values)
        duplicate_prefix = f"{club_prefix}{club_prefix}/"
        while path.startswith(duplicate_prefix):
            path = f"{club_prefix}/{path[len(duplicate_prefix):]}"
        if not path.startswith(f"{club_prefix}/"):
            path = f"{club_prefix}{path}"
        return path

    def external_club_url(endpoint: str, **values: Any) -> str:
        return f"{request.host_url.rstrip('/')}{club_url_path(endpoint, **values)}"

    def find_admin_account_by_email(email: str) -> dict[str, Any] | None:
        registry = current_app.config.get("TENANT_REGISTRY")
        if registry is None:
            return None
        for tenant in registry.all():
            candidate = fetch_coach_account_by_email_fn(
                get_results_db(),
                email=email,
                club_slug=tenant.slug,
            )
            if candidate is not None:
                return candidate
        return None

    def refresh_authenticated_session() -> bool:
        role = session.get("auth_role")
        if role == "coach":
            account_id = session.get("coach_account_id")
            if isinstance(account_id, int):
                account = fetch_coach_account_by_id_fn(get_results_db(), account_id)
            else:
                account = fetch_coach_account_by_email_fn(
                    get_results_db(),
                    email=str(session.get("coach_email") or ""),
                    club_slug=str(session.get("tenant_slug") or ""),
                )
            return apply_coach_account_to_session(session, account, age_groups=age_groups)
        if role == "admin":
            source = str(session.get("admin_auth_source") or "")
            file_emails = admin_login_file_emails_fn()
            normalized_file_emails = {str(item).strip().lower() for item in file_emails}
            admin_email = str(session.get("admin_email") or "").strip().lower()
            if source == "file" or (not source and admin_email in normalized_file_emails):
                return apply_file_admin_to_session(session, allowed_emails=normalized_file_emails)
            account_id = session.get("coach_account_id")
            if isinstance(account_id, int):
                account = fetch_coach_account_by_id_fn(get_results_db(), account_id)
            else:
                account = find_admin_account_by_email(admin_email)
            return apply_database_owner_to_session(session, account)
        return True

    @app.before_request
    def enforce_authentication() -> Response | tuple[Response, int] | None:
        # Let Flask handle unmatched routes via the 404 errorhandler — the
        # 404 page must render for unauthenticated visitors too, not get
        # redirected to /login.
        if request.endpoint is None:
            return None
        endpoint = request.endpoint or ""
        if endpoint not in club_optional_endpoints and not has_explicit_club_slug():
            return club_specific_url_required_response()
        if endpoint in public_endpoints:
            return None
        if session.get("auth_role") in {"coach", "admin"} and not refresh_authenticated_session():
            record_audit_event(
                "auth.session_revoked",
                "Session access was revoked because the account no longer has its recorded privileges.",
                category="authentication",
                level="warning",
                status_code=401,
            )
            session.clear()
        if endpoint in admin_only_endpoints:
            if is_admin_session():
                return None
            if request.path.startswith("/api/"):
                return jsonify({"error": "Admin authentication required"}), 401
            return redirect(url_for("admin_login", next=request.full_path if request.query_string else request.path))
        if endpoint in manager_endpoints:
            if is_admin_session() or is_club_admin_session():
                return None
            if session.get("auth_role") in {"coach", "admin"}:
                if request.path.startswith("/api/"):
                    return jsonify({"error": "Admin privileges required"}), 403
                return forbidden_response()
            return unauthorized_response()
        if is_coach_session():
            coach_scope = get_coach_scope_permissions()
            if coach_scope is not None:
                g.coach_scope = coach_scope
                if not coach_scope_allows_endpoint(endpoint, coach_scope):
                    return forbidden_response()
            return None
        parent_permissions = get_parent_session_permissions()
        if parent_permissions is not None:
            g.parent_permissions = parent_permissions
            if endpoint in coach_only_endpoints or request.method != "GET":
                return forbidden_response()
            if not parent_scope_allows_endpoint(parent_permissions, endpoint):
                return forbidden_response()
            return None
        if session.get("auth_role") == "coach":
            return forbidden_response()
        session.clear()
        return unauthorized_response()

    @app.route("/login", methods=["GET", "POST"])
    @_limit(login_rate_limit, methods=["POST"])
    def login() -> str | Response:
        if is_coach_session():
            return redirect(url_for("index"))

        error = ""
        message = ""
        next_target = request.args.get("next", "")
        registered = request.args.get("registered", "")
        verified = request.args.get("verified", "")
        password_reset = request.args.get("password_reset", "")
        if registered:
            message = (
                "Signup received. Check your inbox for a verification email — "
                "click the link to confirm your address. After verifying, you'll "
                "have read-only access until an admin grants full permissions."
            )
        elif verified:
            message = (
                "Email verified. You can now sign in with read-only access. An "
                "admin will review your account to grant full permissions."
            )
        elif password_reset:
            message = "Password updated. Sign in with your new password."
        if request.method == "POST":
            if not is_valid_csrf():
                return render_template(
                    "login.html",
                    error="Invalid request token.",
                    message=message,
                    next_target=next_target,
                ), 400
            email = request.form.get("email", "").strip().lower()
            password = request.form.get("password", "")
            next_target = request.form.get("next", "")
            tenant_slug = current_tenant().slug
            credentials_valid = is_valid_auth_email(email) and is_bounded_auth_password(password)
            account = (
                fetch_coach_account_by_email_fn(get_results_db(), email=email, club_slug=tenant_slug)
                if credentials_valid
                else None
            )
            password_ok = bool(
                account
                and verify_coach_password_hash_fn(str(account.get("password_hash") or ""), password)
            )
            is_active_account = bool(account and bool(account.get("is_active")))
            is_verified_pending = bool(
                account
                and not is_active_account
                and account.get("email_verified_at")
            )
            if password_ok and (is_active_account or is_verified_pending):
                session.clear()
                session.permanent = True
                session["auth_role"] = "coach"
                session["coach_email"] = email
                session["coach_account_id"] = int(account["coach_account_id"]) if account else None
                session["coach_account_role"] = (
                    str(account.get("role") or "coach") if is_active_account and account else "coach"
                )
                if is_active_account:
                    # Approved: stored scope is authoritative.
                    session["coach_scope_can_view"] = bool(account.get("scope_can_view", 1)) if account else True
                    session["coach_scope_can_share"] = bool(account.get("scope_can_share", 1)) if account else True
                    session["coach_scope_can_upload"] = bool(account.get("scope_can_upload", 1)) if account else True
                    session["coach_scope_can_manage_meets"] = bool(account.get("scope_can_manage_meets", 1)) if account else True
                    scope_gender = str(account.get("scope_gender") or "").strip().upper() if account else ""
                    scope_age_group = str(account.get("scope_age_group") or "").strip() if account else ""
                    session["coach_scope_gender"] = scope_gender if scope_gender in {"", "M", "F"} else ""
                    session["coach_scope_age_group"] = scope_age_group if scope_age_group in age_groups else ""
                else:
                    # Verified but not yet admin-approved → read-only override.
                    session["coach_scope_can_view"] = True
                    session["coach_scope_can_share"] = False
                    session["coach_scope_can_upload"] = False
                    session["coach_scope_can_manage_meets"] = False
                    session["coach_scope_gender"] = ""
                    session["coach_scope_age_group"] = ""
                session["tenant_slug"] = tenant_slug
                record_audit_event(
                    "auth.coach_login",
                    f"Coach signed in to {tenant_slug}.",
                    category="authentication",
                    club_slug=tenant_slug,
                )
                if is_safe_next_path_fn(next_target):
                    return redirect(next_target)
                return redirect(url_for("index"))
            if password_ok and account and not account.get("email_verified_at"):
                error = (
                    "Email not verified. Check your inbox for the verification "
                    "link, or contact an admin."
                )
            else:
                error = "Invalid coach credentials."

        return render_template(
            "login.html",
            error=error,
            message=message,
            next_target=next_target,
        )

    @app.route("/forgot-password", methods=["GET", "POST"])
    @_limit(password_reset_rate_limit, methods=["POST"])
    def forgot_password() -> str | Response:
        tenant = current_tenant()
        if not request.environ.get("swimresults.club_slug"):
            return redirect(url_for("index"))

        error = ""
        request_received = False
        email = ""
        if request.method == "POST":
            if not is_valid_csrf():
                return render_template(
                    "forgot_password.html",
                    error="Invalid request token.",
                    request_received=False,
                    email=email,
                ), 400
            email = request.form.get("email", "").strip().lower()
            if not is_valid_auth_email(email):
                error = "Enter a valid email address."
            else:
                account = fetch_coach_account_by_email_fn(
                    get_results_db(),
                    email=email,
                    club_slug=tenant.slug,
                )
                if account and (account.get("is_active") or account.get("email_verified_at")):
                    now = datetime.now(UTC)
                    token = secrets.token_urlsafe(32)
                    create_password_reset_token_fn(
                        get_results_db(),
                        coach_account_id=int(account["coach_account_id"]),
                        token_hash=hash_share_token_fn(token),
                        created_at=now.isoformat(),
                        expires_at=(now + timedelta(hours=1)).isoformat(),
                    )
                    sent = send_password_reset_email_fn(
                        to=email,
                        club_name=tenant.display_name,
                        reset_url=external_club_url("reset_password", token=token),
                    )
                    if sent:
                        record_audit_event(
                            "auth.password_reset_requested",
                            "Password reset email sent.",
                            category="authentication",
                            club_slug=tenant.slug,
                            actor_type="anonymous",
                            actor_id=int(account["coach_account_id"]),
                            actor_email=email,
                        )
                request_received = True

        return render_template(
            "forgot_password.html",
            error=error,
            request_received=request_received,
            email=email,
        )

    @app.route("/reset-password/<token>", methods=["GET", "POST"])
    @_limit(password_reset_token_rate_limit, methods=["GET", "POST"])
    def reset_password(token: str) -> str | Response:
        connection = get_results_db()
        club_slug = str(request.environ.get("swimresults.club_slug") or "")
        token_hash = hash_share_token_fn(token)
        candidate = fetch_password_reset_token_fn(
            connection,
            token_hash=token_hash,
            club_slug=club_slug,
        )
        token_valid = bool(candidate and not is_expired_fn(candidate.get("expires_at")))
        error = ""

        if request.method == "POST" and token_valid:
            if not is_valid_csrf():
                return render_template(
                    "reset_password.html",
                    token_valid=True,
                    error="Invalid request token.",
                    token=token,
                ), 400
            password = request.form.get("password", "")
            confirm_password = request.form.get("confirm_password", "")
            if len(password) < 8:
                error = "Password must be at least 8 characters."
            elif len(password) > MAX_AUTH_PASSWORD_LENGTH or len(confirm_password) > MAX_AUTH_PASSWORD_LENGTH:
                error = f"Password must be {MAX_AUTH_PASSWORD_LENGTH} characters or fewer."
            elif password != confirm_password:
                error = "Passwords do not match."
            else:
                record = reset_password_with_token_fn(
                    connection,
                    token_hash=token_hash,
                    club_slug=club_slug,
                    password_hash=generate_password_hash(password),
                    reset_at=datetime.now(UTC).isoformat(),
                )
                if record is not None:
                    record_audit_event(
                        "auth.password_reset_completed",
                        "Coach password reset completed.",
                        category="authentication",
                        club_slug=club_slug,
                        actor_type="anonymous",
                        actor_id=int(record["coach_account_id"]),
                        actor_email=str(record.get("email") or ""),
                    )
                    return redirect(url_for("login", password_reset="1"))
                token_valid = False

        return render_template(
            "reset_password.html",
            token_valid=token_valid,
            error=error,
            token=token,
        ), (200 if token_valid else 403)

    @app.route("/signup", methods=["GET", "POST"])
    @_limit(signup_rate_limit, methods=["POST"])
    def signup() -> str | Response:
        if is_coach_session():
            return redirect(url_for("index"))

        tenant = current_tenant()
        explicit_slug = request.environ.get("swimresults.club_slug")
        if not explicit_slug:
            return redirect(url_for("index"))

        error = ""
        allowed_domains = domain_rules_label()
        if request.method == "POST":
            if not is_valid_csrf():
                return render_template(
                    "signup.html",
                    error="Invalid request token.",
                    club_slug=tenant.slug,
                    club_name=tenant.display_name,
                    allowed_domains=allowed_domains,
                ), 400

            email = request.form.get("email", "").strip().lower()
            password = request.form.get("password", "")
            confirm_password = request.form.get("confirm_password", "")
            mapped_slug = club_slug_for_email(email)

            if not is_valid_auth_email(email):
                error = "Enter a valid club email address."
            elif mapped_slug is None:
                error = f"Use a club email address: {allowed_domains}."
            elif mapped_slug != tenant.slug:
                error = f"Email domain does not match this club. Use /club/{mapped_slug}/signup."
            elif len(password) < 8:
                error = "Password must be at least 8 characters."
            elif len(password) > MAX_AUTH_PASSWORD_LENGTH or len(confirm_password) > MAX_AUTH_PASSWORD_LENGTH:
                error = f"Password must be {MAX_AUTH_PASSWORD_LENGTH} characters or fewer."
            elif password != confirm_password:
                error = "Passwords do not match."
            else:
                existing = fetch_coach_account_by_email_fn(get_results_db(), email=email, club_slug=tenant.slug)
                if existing is not None:
                    error = "A coach account with this email already exists for this club."

            if not error:
                connection = get_results_db()
                now = datetime.now(UTC)
                account_id = create_coach_account_fn(
                    connection,
                    email=email,
                    club_slug=tenant.slug,
                    password_hash=generate_password_hash(password),
                    created_at=now.isoformat(),
                )
                token = secrets.token_urlsafe(32)
                create_email_verification_token_fn(
                    connection,
                    coach_account_id=account_id,
                    token_hash=hash_share_token_fn(token),
                    created_at=now.isoformat(),
                    expires_at=(now + timedelta(hours=24)).isoformat(),
                )
                verify_url = external_club_url("verify_email", token=token)
                send_verification_email_fn(
                    to=email,
                    club_name=tenant.display_name,
                    verify_url=verify_url,
                )
                record_audit_event(
                    "member.signup",
                    f"New coach signup created for {email}.",
                    category="membership",
                    club_slug=tenant.slug,
                    actor_type="anonymous",
                    actor_id=account_id,
                    actor_email=email,
                )
                return redirect(url_for("login", registered="1", next=""))

        return render_template(
            "signup.html",
            error=error,
            club_slug=tenant.slug,
            club_name=tenant.display_name,
            allowed_domains=allowed_domains,
        )

    @app.get("/verify-email/<token>")
    @_limit(email_verification_rate_limit, methods=["GET"])
    def verify_email(token: str) -> str | Response:
        connection = get_results_db()
        club_slug = str(request.environ.get("swimresults.club_slug") or "")
        record = consume_email_verification_token_fn(
            connection,
            token_hash=hash_share_token_fn(token),
            consumed_at=datetime.now(UTC).isoformat(),
            club_slug=club_slug,
        )
        if record is None or is_expired_fn(record.get("expires_at")):
            return render_template(
                "verify_email.html",
                success=False,
                club_slug=club_slug,
            ), 403
        mark_coach_email_verified_fn(
            connection,
            int(record["coach_account_id"]),
            verified_at=datetime.now(UTC).isoformat(),
        )
        record_audit_event(
            "member.email_verified",
            "Coach email address verified.",
            category="membership",
            club_slug=str(club_slug or ""),
            actor_type="anonymous",
            actor_id=int(record["coach_account_id"]),
        )
        return render_template(
            "verify_email.html",
            success=True,
            club_slug=club_slug,
        )

    @app.route("/logout", methods=["GET", "POST"])
    def logout() -> Response:
        session.clear()
        return redirect(url_for("login"))

    # ------------------------------------------------------------------
    # Admin routes sit at the top level. The bootstrap login file and active
    # database owner accounts are the only global identities; club admins stay
    # within their club's Manage page.
    # ------------------------------------------------------------------

    @app.route("/admin/login", methods=["GET", "POST"])
    @_limit(login_rate_limit, methods=["POST"])
    def admin_login() -> str | Response:
        if is_admin_session():
            return redirect(url_for("admin_dashboard"))
        error = ""
        next_target = request.args.get("next", "")
        if request.method == "POST":
            if not is_valid_csrf():
                return render_template(
                    "admin_login.html",
                    error="Invalid request token.",
                    next_target=next_target,
                ), 400
            email = request.form.get("email", "").strip().lower()
            password = request.form.get("password", "")
            next_target = request.form.get("next", "")

            credentials_valid = is_valid_auth_email(email) and is_bounded_auth_password(password)
            file_ok = credentials_valid and verify_admin_credentials_fn(email, password)
            db_ok = False
            promoted_account: dict[str, Any] | None = None
            materialized_account_id: int | None = None
            session_admin_role = "owner"
            if credentials_valid and not file_ok:
                # Owner accounts are global identities but retain a home-club row.
                registry = current_app.config.get("TENANT_REGISTRY")
                if registry is not None:
                    for tenant in registry.all():
                        candidate = fetch_coach_account_by_email_fn(
                            get_results_db(), email=email, club_slug=tenant.slug
                        )
                        if candidate and bool(candidate.get("is_active")) and str(candidate.get("role") or "") == "owner":
                            if verify_password_with_optional_pepper(
                                str(candidate.get("password_hash") or ""),
                                password,
                            ):
                                db_ok = True
                                promoted_account = candidate
                                session_admin_role = "owner"
                                break
            else:
                # File-based admin sign-in materializes a coach row with
                # `role='owner'` against the default tenant so the owner
                # exists in the DB as a real role and can be referenced
                # from the admin UI.
                registry = current_app.config.get("TENANT_REGISTRY")
                if registry is not None:
                    default_slug = registry.default.slug
                    file_hash = admin_login_password_hash_fn(email) or ""
                    if file_hash:
                        materialized_account_id = upsert_owner_account_fn(
                            get_results_db(),
                            email=email,
                            password_hash=file_hash,
                            club_slug=default_slug,
                            created_at=datetime.now(UTC).isoformat(),
                            approved_at=datetime.now(UTC).isoformat(),
                        )
                session_admin_role = "owner"

            if file_ok or db_ok:
                session.clear()
                session.permanent = True
                session["auth_role"] = "admin"
                session["admin_email"] = email
                session["admin_account_role"] = session_admin_role
                session["admin_auth_source"] = "file" if file_ok else "database"
                if promoted_account:
                    session["coach_account_id"] = int(promoted_account["coach_account_id"])
                elif materialized_account_id is not None:
                    session["coach_account_id"] = materialized_account_id
                record_audit_event(
                    "auth.admin_login",
                    f"{session_admin_role.title()} signed in to the admin console.",
                    category="authentication",
                    actor_email=email,
                )
                if is_safe_next_path_fn(next_target):
                    return redirect(next_target)
                return redirect(url_for("admin_dashboard"))
            error = "Invalid admin credentials."

        return render_template("admin_login.html", error=error, next_target=next_target)

    @app.get("/admin")
    @app.get("/admin/")
    def admin_dashboard() -> str:
        registry = current_app.config.get("TENANT_REGISTRY")
        clubs: list[dict[str, str]] = []
        if registry is not None:
            for tenant in registry.all():
                clubs.append(
                    {
                        "slug": tenant.slug,
                        "name": tenant.display_name,
                        "results_url": f"/club/{tenant.slug}/",
                        "spreadsheet_url": f"/club/{tenant.slug}/spreadsheet",
                        "share_links_url": f"/club/{tenant.slug}/share-links",
                        "manage_url": f"/club/{tenant.slug}/manage",
                        "edit_url": url_for("admin_club_edit", slug=tenant.slug),
                    }
                )
        accounts = [
            row
            for row in list_coach_accounts_fn(get_results_db())
            if row.get("is_active") or row.get("email_verified_at")
        ]
        for row in accounts:
            row["created_at_display"] = format_datetime_label(row.get("created_at"))
            row["approved_at_display"] = format_datetime_label(row.get("approved_at"))
        pending = [row for row in accounts if not row.get("is_active") and row.get("email_verified_at")]
        admins_in_file = admin_login_file_emails_fn()
        return render_template(
            "admin_dashboard.html",
            clubs=clubs,
            accounts=accounts,
            pending_count=len(pending),
            admins_in_file=admins_in_file,
        )

    def _admin_writes_allowed_on(account: dict[str, Any]) -> bool:
        """Owners can act on anyone. Non-owner admins can act on coaches and
        on other (non-owner) admins, but NOT on owners."""
        if is_owner_session():
            return True
        return str(account.get("role") or "coach") != "owner"

    def _club_write_target_allowed(account: dict[str, Any]) -> bool:
        # Sensitive guardrail: club manage endpoints can only mutate accounts
        # within the active tenant, and never owner rows.
        if str(account.get("club_slug") or "") != current_tenant().slug:
            return False
        if str(account.get("role") or "coach") == "owner":
            return False
        return True

    def _club_manage_is_self_target(account: dict[str, Any]) -> bool:
        actor_id = session.get("coach_account_id")
        if not isinstance(actor_id, int):
            return False
        return int(account.get("coach_account_id") or 0) == actor_id

    @app.post("/admin/coaches/<int:coach_account_id>/approve")
    def admin_coach_approve(coach_account_id: int) -> Response:
        return Response("Use the club Manage page to approve requests.", status=403)

    @app.post("/admin/coaches/<int:coach_account_id>/revoke")
    def admin_coach_revoke(coach_account_id: int) -> Response:
        return Response("Use the club Manage page to modify accounts.", status=403)

    @app.post("/admin/coaches/<int:coach_account_id>/promote")
    def admin_coach_promote(coach_account_id: int) -> Response:
        return Response("Use the club Manage page to modify roles.", status=403)

    @app.get("/manage")
    def club_manage() -> str | Response:
        if not (is_admin_session() or is_club_admin_session()):
            return forbidden_response()
        connection = get_results_db()
        accounts = [
            row
            for row in list_coach_accounts_by_club_fn(connection, club_slug=current_tenant().slug)
            if row.get("is_active") or row.get("email_verified_at")
        ]
        for row in accounts:
            row["created_at_display"] = format_datetime_label(row.get("created_at"))
            row["approved_at_display"] = format_datetime_label(row.get("approved_at"))
        pending = [row for row in accounts if not row.get("is_active") and row.get("email_verified_at")]
        groups = list_groups_fn(connection)
        for grp in groups:
            grp["created_at_display"] = format_datetime_label(grp.get("created_at"))
            grp["updated_at_display"] = format_datetime_label(grp.get("updated_at"))
        return render_template(
            "club_manage.html",
            accounts=accounts,
            pending_count=len(pending),
            age_groups=age_groups,
            groups=groups,
            export_seasons=available_seasons_fn(connection),
            export_courses=SPREADSHEET_COURSE_OPTIONS,
            roster_import_summary={
                key: request.args.get(key, type=int)
                for key in (
                    "parsed_rows",
                    "swimmer_rows",
                    "created_profiles",
                    "existing_profiles",
                    "updated_existing_profiles",
                    "skipped_non_swimmers",
                    "skipped_missing_id",
                    "provisional_profiles",
                )
                if request.args.get(key) is not None
            }
            if request.args.get("roster_imported")
            else None,
        )

    @app.post("/manage/roster/import")
    def club_manage_roster_import() -> Response:
        if not is_valid_csrf():
            return Response("Invalid request token.", status=400)
        uploaded = request.files.get("roster_file")
        if uploaded is None or not uploaded.filename:
            return Response("Choose a roster .xlsx or .csv file.", status=400)
        filename = secure_filename(uploaded.filename)
        suffix = Path(filename).suffix.lower()
        if suffix not in {".xlsx", ".csv"}:
            return Response("Roster import supports .xlsx and .csv files only.", status=400)

        temp_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as handle:
                temp_path = Path(handle.name)
                uploaded.save(handle)
            members = parse_roster_file(temp_path)
            summary = import_roster_profiles(
                get_results_db(),
                members,
                imported_at=datetime.now(UTC).isoformat(),
                source_label=filename,
            )
        except ValueError as exc:
            return Response(str(exc), status=400)
        finally:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)

        record_audit_event(
            "member.roster_import",
            f"Imported roster file {filename}: {summary.created_profiles} new profiles, {summary.updated_existing_profiles} updated.",
            category="membership",
            metadata={"filename": filename, **summary.to_dict()},
        )
        return redirect(url_for("club_manage", roster_imported="1", **summary.to_dict()))

    @app.post("/manage/coaches/<int:coach_account_id>/approve")
    def club_manage_approve(coach_account_id: int) -> Response:
        if not is_valid_csrf():
            return Response("Invalid request token.", status=400)
        connection = get_results_db()
        account = fetch_coach_account_by_id_fn(connection, coach_account_id)
        if account is None:
            return Response("Coach account not found.", status=404)
        if not _club_write_target_allowed(account):
            return Response("Account is outside this club or protected.", status=403)
        if not account.get("email_verified_at"):
            return Response("Email verification is required before approval.", status=400)
        set_coach_account_active_fn(
            connection,
            coach_account_id,
            is_active=True,
            approved_at=datetime.now(UTC).isoformat(),
        )
        record_audit_event(
            "member.approved",
            f"Approved coach account {account.get('email')}.",
            category="membership",
            metadata={"target_account_id": coach_account_id, "target_email": account.get("email")},
        )
        return redirect(url_for("club_manage"))

    @app.post("/manage/coaches/<int:coach_account_id>/deny")
    def club_manage_deny(coach_account_id: int) -> Response:
        if not is_valid_csrf():
            return Response("Invalid request token.", status=400)
        connection = get_results_db()
        account = fetch_coach_account_by_id_fn(connection, coach_account_id)
        if account is None:
            return Response("Coach account not found.", status=404)
        if not _club_write_target_allowed(account):
            return Response("Account is outside this club or protected.", status=403)
        if bool(account.get("is_active")):
            return Response("Only pending signups can be denied.", status=400)
        delete_coach_account_fn(connection, coach_account_id)
        record_audit_event(
            "member.denied",
            f"Denied pending coach signup {account.get('email')}.",
            category="membership",
            metadata={"target_account_id": coach_account_id, "target_email": account.get("email")},
        )
        return redirect(url_for("club_manage"))

    @app.post("/manage/coaches/<int:coach_account_id>/role")
    def club_manage_set_role(coach_account_id: int) -> Response:
        if not is_valid_csrf():
            return Response("Invalid request token.", status=400)
        target_role = str(request.form.get("target_role") or "").strip().lower()
        if target_role not in {"coach", "admin"}:
            return Response("Unsupported role.", status=400)

        connection = get_results_db()
        account = fetch_coach_account_by_id_fn(connection, coach_account_id)
        if account is None:
            return Response("Coach account not found.", status=404)
        if not _club_write_target_allowed(account):
            return Response("Account is outside this club or protected.", status=403)
        if _club_manage_is_self_target(account):
            return Response("You cannot modify your own role.", status=400)
        if str(account.get("role") or "coach") == target_role:
            return redirect(url_for("club_manage"))
        set_coach_account_role_fn(connection, coach_account_id, role=target_role)
        record_audit_event(
            "member.role_changed",
            f"Changed {account.get('email')} from {account.get('role')} to {target_role}.",
            category="membership",
            metadata={"target_account_id": coach_account_id, "target_email": account.get("email"), "new_role": target_role},
        )
        return redirect(url_for("club_manage"))

    @app.post("/manage/coaches/<int:coach_account_id>/remove")
    def club_manage_remove(coach_account_id: int) -> Response:
        if not is_valid_csrf():
            return Response("Invalid request token.", status=400)
        connection = get_results_db()
        account = fetch_coach_account_by_id_fn(connection, coach_account_id)
        if account is None:
            return Response("Coach account not found.", status=404)
        if not _club_write_target_allowed(account):
            return Response("Account is outside this club or protected.", status=403)
        if _club_manage_is_self_target(account):
            return Response("You cannot remove your own account.", status=400)
        delete_coach_account_fn(connection, coach_account_id)
        record_audit_event(
            "member.removed",
            f"Removed coach account {account.get('email')}.",
            category="membership",
            metadata={"target_account_id": coach_account_id, "target_email": account.get("email")},
        )
        return redirect(url_for("club_manage"))

    @app.post("/manage/coaches/<int:coach_account_id>/scope")
    def club_manage_set_scope(coach_account_id: int) -> Response:
        if not is_valid_csrf():
            return Response("Invalid request token.", status=400)

        access_mode = str(request.form.get("scope_access") or "").strip().lower()
        if access_mode:
            access_modes = {
                "full": (True, True, True),
                "view_share": (True, True, False),
                "view_upload": (True, False, True),
                "view_only": (True, False, False),
                "none": (False, False, False),
            }
            if access_mode not in access_modes:
                return Response("Unsupported access scope.", status=400)
            can_view, can_share, can_upload = access_modes[access_mode]
        else:
            # Backward compatibility for older forms using checkboxes.
            can_view = request.form.get("scope_can_view") == "on"
            can_share = request.form.get("scope_can_share") == "on"
            can_upload = request.form.get("scope_can_upload") == "on"
        can_manage_meets = request.form.get("scope_can_manage_meets") == "on"
        allowed_gender = str(request.form.get("scope_gender") or "").strip().upper()
        allowed_age_group = str(request.form.get("scope_age_group") or "").strip()
        if allowed_gender not in {"", "M", "F"}:
            return Response("Unsupported gender scope.", status=400)
        if allowed_age_group and allowed_age_group not in age_groups:
            return Response("Unsupported age-group scope.", status=400)
        if can_share and not can_view:
            return Response("Share scope requires view scope.", status=400)

        connection = get_results_db()
        account = fetch_coach_account_by_id_fn(connection, coach_account_id)
        if account is None:
            return Response("Coach account not found.", status=404)
        if not _club_write_target_allowed(account):
            return Response("Account is outside this club or protected.", status=403)
        if str(account.get("role") or "coach") != "coach":
            return Response("Scope edits apply to coach accounts only.", status=400)

        set_coach_account_scope_fn(
            connection,
            coach_account_id,
            can_view=can_view,
            can_share=can_share,
            can_upload=can_upload,
            can_manage_meets=can_manage_meets,
            allowed_gender=allowed_gender,
            allowed_age_group=allowed_age_group,
        )
        record_audit_event(
            "member.scope_changed",
            f"Updated access scope for {account.get('email')}.",
            category="membership",
            metadata={
                "target_account_id": coach_account_id,
                "target_email": account.get("email"),
                "can_view": can_view,
                "can_share": can_share,
                "can_upload": can_upload,
                "can_manage_meets": can_manage_meets,
                "gender": allowed_gender,
                "age_group": allowed_age_group,
            },
        )
        return redirect(url_for("club_manage"))

    # ------------------------------------------------------------------
    # Manage Groups — coach-defined swimmer groups, scoped per club.
    # ------------------------------------------------------------------

    def _manager_can_write() -> bool:
        return is_admin_session() or is_club_admin_session()

    @app.get("/manage/groups")
    def club_manage_groups_list() -> Any:
        if not _manager_can_write():
            return forbidden_response()
        rows = list_groups_fn(get_results_db())
        return jsonify({"groups": rows})

    @app.post("/manage/groups")
    def club_manage_group_create() -> Any:
        if not _manager_can_write():
            return forbidden_response()
        if not is_valid_csrf():
            return jsonify({"error": "Invalid request token."}), 400
        payload = request_json_object()
        if payload is None:
            return jsonify({"error": "JSON body must be an object."}), 400
        payload = payload or request.form.to_dict()
        name = str(payload.get("name") or "").strip()
        description = str(payload.get("description") or "").strip()
        if not name:
            return jsonify({"error": "Group name is required."}), 400
        try:
            group_id = create_group_fn(
                get_results_db(),
                name=name,
                description=description,
                created_by=session.get("admin_email") or session.get("coach_email") or "system",
                created_at=datetime.now(UTC).isoformat(),
            )
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        record_audit_event(
            "group.created",
            f"Created swimmer group {name}.",
            category="groups",
            metadata={"group_id": group_id},
        )
        return jsonify({"group_id": group_id})

    @app.get("/manage/groups/<int:group_id>/members")
    def club_manage_group_members(group_id: int) -> Any:
        if not _manager_can_write():
            return forbidden_response()
        connection = get_results_db()
        group = fetch_group_fn(connection, group_id)
        if group is None:
            return jsonify({"error": "Group not found."}), 404
        member_ids = sorted(fetch_group_member_ids_fn(connection, group_id))
        return jsonify({"group": group, "swimmer_ids": member_ids})

    @app.post("/manage/groups/<int:group_id>")
    def club_manage_group_update(group_id: int) -> Any:
        if not _manager_can_write():
            return forbidden_response()
        if not is_valid_csrf():
            return jsonify({"error": "Invalid request token."}), 400
        connection = get_results_db()
        if fetch_group_fn(connection, group_id) is None:
            return jsonify({"error": "Group not found."}), 404
        payload = request_json_object()
        if payload is None:
            return jsonify({"error": "JSON body must be an object."}), 400
        payload = payload or request.form.to_dict()
        name = str(payload.get("name") or "").strip()
        description = str(payload.get("description") or "").strip()
        if not name:
            return jsonify({"error": "Group name is required."}), 400
        try:
            update_group_fn(
                connection,
                group_id,
                name=name,
                description=description,
                updated_at=datetime.now(UTC).isoformat(),
            )
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        record_audit_event(
            "group.updated",
            f"Updated swimmer group {name}.",
            category="groups",
            metadata={"group_id": group_id},
        )
        return jsonify({"ok": True})

    @app.post("/manage/groups/<int:group_id>/delete")
    def club_manage_group_delete(group_id: int) -> Any:
        if not _manager_can_write():
            return forbidden_response()
        if not is_valid_csrf():
            return jsonify({"error": "Invalid request token."}), 400
        connection = get_results_db()
        if fetch_group_fn(connection, group_id) is None:
            return jsonify({"error": "Group not found."}), 404
        delete_group_fn(connection, group_id)
        record_audit_event(
            "group.deleted",
            f"Deleted swimmer group {group_id}.",
            category="groups",
            metadata={"group_id": group_id},
        )
        return jsonify({"ok": True})

    @app.post("/manage/groups/<int:group_id>/members")
    def club_manage_group_members_set(group_id: int) -> Any:
        if not _manager_can_write():
            return forbidden_response()
        if not is_valid_csrf():
            return jsonify({"error": "Invalid request token."}), 400
        connection = get_results_db()
        if fetch_group_fn(connection, group_id) is None:
            return jsonify({"error": "Group not found."}), 404
        payload = request_json_object()
        if payload is None:
            return jsonify({"error": "JSON body must be an object."}), 400
        raw_ids = payload.get("swimmer_ids")
        if not isinstance(raw_ids, list):
            return jsonify({"error": "swimmer_ids must be a list."}), 400
        cleaned: list[int] = []
        for entry in raw_ids:
            try:
                cleaned.append(int(entry))
            except (TypeError, ValueError):
                continue
        replace_group_members_fn(
            connection,
            group_id,
            swimmer_ids=cleaned,
            added_at=datetime.now(UTC).isoformat(),
        )
        record_audit_event(
            "group.members_changed",
            f"Updated swimmer group {group_id} membership to {len(cleaned)} swimmers.",
            category="groups",
            metadata={"group_id": group_id, "member_count": len(cleaned)},
        )
        return jsonify({"ok": True, "member_count": len(cleaned)})

    @app.get("/share/access/<token>")
    @_limit(share_access_rate_limit, methods=["GET"])
    def share_access(token: str) -> str | Response:
        connection = get_results_db()
        row = fetch_share_link_by_token_hash_fn(connection, hash_share_token_fn(token))
        if row is None or not can_activate_share_link_fn(row):
            return Response("This share link is invalid or expired.", status=403)
        increment_share_link_usage_fn(connection, int(row["share_link_id"]), used_at=datetime.now(UTC).isoformat())
        session.clear()
        session.permanent = True
        session["auth_role"] = "parent"
        session["tenant_slug"] = current_tenant().slug
        session["share_link_id"] = row["share_link_id"]
        permissions = build_parent_permissions_fn(row)
        session["parent_share_scope"] = permissions["scope"]
        session["parent_allowed_season_id"] = permissions["allowed_season_id"]
        session["parent_allowed_gender"] = permissions["allowed_gender"]
        session["parent_allowed_age_group"] = permissions["allowed_age_group"]
        record_audit_event(
            "share.accessed",
            f"Parent share link {row['share_link_id']} was opened.",
            category="sharing",
            actor_type="parent",
            actor_id=int(row["share_link_id"]),
            metadata={"scope": permissions["scope"]},
        )
        landing_path = share_link_landing_path_fn(row)
        if landing_path == "/spreadsheet":
            return redirect(url_for("spreadsheet"))
        return redirect(url_for("index"))

    def create_share_link_submission(
        connection: Any,
        *,
        form_data: dict[str, Any],
        available_season_ids: set[int],
    ) -> tuple[str, str]:
        error = ""
        label = str(form_data.get("label", "")).strip() or share_link_default_label
        expires_option = str(form_data.get("expires_option", "")).strip().lower()
        expires_hours_text = str(form_data.get("expires_hours", "")).strip()
        share_scope = normalize_parent_share_scope_fn(str(form_data.get("share_scope", "")))
        allowed_season_text = str(form_data.get("allowed_season_id", "")).strip()
        allowed_gender = str(form_data.get("allowed_gender", "")).strip()
        allowed_age_group = str(form_data.get("allowed_age_group", "")).strip()
        coach_scope = get_coach_scope_permissions()

        if not expires_hours_text:
            option_to_hours = {
                "24h": "24",
                "7d": "168",
                "30d": "720",
                "never": str(24 * 365 * 100),
            }
            expires_hours_text = option_to_hours.get(expires_option, str(share_link_default_hours))

        try:
            expires_hours = int(expires_hours_text)
            if expires_hours <= 0:
                raise ValueError("hours")
        except ValueError:
            return "", "Expiration hours must be a positive integer."

        allowed_season_id: int | None = None
        if share_scope == parent_share_scope_spreadsheet_group:
            try:
                allowed_season_id = int(allowed_season_text)
            except ValueError:
                error = "Season is required for spreadsheet group sharing."
            if not error and allowed_season_id not in available_season_ids:
                error = "Selected season is not valid."
            if not error and allowed_gender not in {"M", "F"}:
                error = "Gender is required for spreadsheet group sharing."
            if not error and allowed_age_group not in age_groups:
                error = "Age group is required for spreadsheet group sharing."
            if error:
                return "", error
        elif share_scope == parent_share_scope_results_page:
            allowed_season_id = None
            if allowed_gender not in {"", "M", "F"}:
                return "", "Gender filter is not valid."
            if allowed_age_group and allowed_age_group not in age_groups:
                return "", "Age group filter is not valid."
        else:
            allowed_season_id = None
            allowed_gender = ""
            allowed_age_group = ""

        if coach_scope:
            scope_gender = str(coach_scope.get("allowed_gender") or "")
            scope_age_group = str(coach_scope.get("allowed_age_group") or "")
            if share_scope == parent_share_scope_spreadsheet:
                if scope_gender or scope_age_group:
                    return "", "Scoped coaches cannot create unrestricted spreadsheet links."
            if scope_gender and allowed_gender != scope_gender:
                return "", "Share link gender must match your coach scope."
            if scope_age_group and allowed_age_group != scope_age_group:
                return "", "Share link age group must match your coach scope."

        token = secrets.token_urlsafe(32)
        now = datetime.now(UTC)
        share_link_id = create_share_link_fn(
            connection,
            token_hash=hash_share_token_fn(token),
            token_plaintext=token,
            label=label,
            created_by=session.get("coach_email") or session.get("admin_email") or "system",
            created_at=now.isoformat(),
            expires_at=(now + timedelta(hours=expires_hours)).isoformat(),
            share_scope=share_scope,
            allowed_season_id=allowed_season_id,
            allowed_gender=allowed_gender,
            allowed_age_group=allowed_age_group,
        )
        record_audit_event(
            "share.created",
            f"Created share link {label}.",
            category="sharing",
            metadata={
                "share_link_id": share_link_id,
                "label": label,
                "scope": share_scope,
                "expires_hours": expires_hours,
                "allowed_season_id": allowed_season_id,
                "allowed_gender": allowed_gender,
                "allowed_age_group": allowed_age_group,
            },
        )
        return external_club_url("share_access", token=token), ""

    @app.route("/share-links", methods=["GET", "POST"])
    def share_links() -> str | Response:
        if not is_coach_session():
            return forbidden_response()

        created_link_url = ""
        error = ""
        connection = get_results_db()
        season_rows = available_seasons_fn(connection)
        available_season_ids = {int(row["id"]) for row in season_rows}
        if request.method == "POST":
            if not is_valid_csrf():
                error = "Invalid request token."
            else:
                created_link_url, error = create_share_link_submission(
                    connection,
                    form_data=request.form.to_dict(),
                    available_season_ids=available_season_ids,
                )

        rows = list_share_links_fn(connection)
        for row in rows:
            row["is_active"] = bool(not row["revoked_at"] and not is_expired_fn(row["expires_at"]))
            row["scope_label"] = parent_share_scope_label_fn(row.get("share_scope"))
            row["created_at_display"] = format_datetime_label(row.get("created_at"))
            row["expires_at_display"] = format_datetime_label(row.get("expires_at"))
            token_plaintext = str(row.get("token_plaintext") or "").strip()
            if token_plaintext:
                row["share_link_url"] = external_club_url("share_access", token=token_plaintext)
            else:
                row["share_link_url"] = ""
            sid = row.get("allowed_season_id")
            if sid is not None:
                start_year = 1996 + int(sid)
                row["season_label"] = f"{str(start_year)[-2:]}-{str(start_year + 1)[-2:]}"
            else:
                row["season_label"] = None
        return render_template(
            "share_links.html",
            links=rows,
            created_link_url=created_link_url,
            error=error,
            seasons=season_rows,
            age_groups=age_groups,
        )

    @app.post("/api/share-links")
    def api_share_links_create() -> Any:
        if not is_coach_session():
            return forbidden_response()
        if not is_valid_csrf():
            return jsonify({"error": "Invalid request token."}), 400

        payload = request_json_object()
        if payload is None:
            return jsonify({"error": "JSON body must be an object."}), 400
        if not payload:
            payload = request.form.to_dict()

        connection = get_results_db()
        season_rows = available_seasons_fn(connection)
        available_season_ids = {int(row["id"]) for row in season_rows}
        created_link_url, error = create_share_link_submission(
            connection,
            form_data=payload,
            available_season_ids=available_season_ids,
        )
        if error:
            return jsonify({"error": error}), 400
        return jsonify({"created_link_url": created_link_url})

    @app.post("/share-links/<int:share_link_id>/revoke")
    def share_link_revoke(share_link_id: int) -> Response:
        if not is_coach_session():
            return forbidden_response()
        if not is_valid_csrf():
            return Response("Invalid request token.", status=400)
        connection = get_results_db()
        row = fetch_share_link_by_id_fn(connection, share_link_id)
        revoke_share_link_fn(connection, share_link_id, revoked_at=datetime.now(UTC).isoformat())
        record_audit_event(
            "share.revoked",
            f"Revoked share link {row.get('label') if row else share_link_id}.",
            category="sharing",
            metadata={"share_link_id": share_link_id, "label": row.get("label") if row else None},
        )
        return redirect(url_for("share_links"))

    @app.route("/help")
    def help() -> str:
        return render_template("help.html")
