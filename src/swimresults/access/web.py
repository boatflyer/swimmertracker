from __future__ import annotations
from swimresults.access.context import (
    forbidden_response,
    effective_auth_role,
    is_family_preview,
    get_coach_scope_permissions,
    is_admin_session,
    is_any_owner_session,
    is_club_admin_session,
    is_coach_session,
    session_matches_current_tenant,
)

from typing import Any, Callable
from time import time

from flask import (
    Flask,
    Response,
    current_app,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.exceptions import HTTPException

from swimresults.admin.audit.service import record_audit_event
from swimresults.access.admin_login import admin_login_file_emails
from swimresults.access.repository import (
    fetch_coach_account_by_email,
    fetch_coach_account_by_id,
    fetch_share_link_by_id,
    parent_group_swimmer_names as fetch_parent_group_swimmer_names,
)
from swimresults.access.session_security import (
    apply_coach_account_to_session,
    apply_database_owner_to_session,
    apply_file_admin_to_session,
)
from swimresults.access.service import (
    build_parent_permissions,
    is_share_link_active,
    is_valid_auth_email,
)
from swimresults.access.share_expiration import SHARE_EXPIRATION_OPTIONS
from swimresults.platform.request_db import current_tenant, get_results_db
from swimresults.platform.request_limits import RequestLimits
from swimresults.shared.constants import (
    AGE_GROUPS,
    NATIONAL_AGE_GROUPS,
    PARENT_SHARE_SCOPE_RESULTS_PAGE,
    PARENT_SHARE_SCOPE_SPREADSHEET,
    PARENT_SHARE_SCOPE_SPREADSHEET_GROUP,
)
from swimresults.shared.web_security import (
    get_or_create_csrf_token,
    is_valid_csrf_request,
)
from swimresults.athletes.rosters.repository import fetch_season_roster
from swimresults.athletes.rosters.service import (
    current_course_type,
    current_season_defaults,
    current_season_id,
)


def register_auth_routes(
    app: Flask,
    *,
    limiter: Any | None = None,
    request_limits: RequestLimits | None = None,
) -> None:
    age_groups = AGE_GROUPS
    parent_share_scope_results_page = PARENT_SHARE_SCOPE_RESULTS_PAGE
    parent_share_scope_spreadsheet = PARENT_SHARE_SCOPE_SPREADSHEET
    parent_share_scope_spreadsheet_group = PARENT_SHARE_SCOPE_SPREADSHEET_GROUP
    scope_age_groups = tuple(dict.fromkeys((*age_groups, *NATIONAL_AGE_GROUPS)))
    public_endpoints = {
        "demo",
        "entry_signup",
        "entry_recovery",
        "index",
        "login",
        "legacy_club_login",
        "signup",
        "verify_email",
        "forgot_password",
        "reset_password",
        "logout",
        "share_access",
        "invitation_accept", "account_email_confirm",
        "branding_logo",
        "health",
        "static",
        "admin_login",
        "robots_txt",
    }
    club_optional_endpoints = {
        "demo",
        "entry_signup",
        "entry_recovery",
        "athlete_transfers",
        "index",
        "login",
        "health",
        "static",
        "logout",
        "admin_login",
        "admin_dashboard",
        "robots_txt",
        "admin_coaches",
        "admin_coach_approve",
        "admin_coach_revoke",
        "admin_coach_promote",
        "admin_club_new",
        "admin_club_create",
        "admin_club_edit",
        "admin_club_update",
        "admin_club_delete",
        "admin_diagnostics",
        "admin_diagnostics_metrics",
        "admin_app_restart",
    }
    admin_only_endpoints = {
        "athlete_transfers",
        "admin_dashboard",
        "admin_coaches",
        "admin_coach_approve",
        "admin_coach_revoke",
        "admin_coach_promote",
        "admin_club_new",
        "admin_club_create",
        "admin_club_edit",
        "admin_club_update",
        "admin_club_delete",
        "admin_diagnostics",
        "admin_diagnostics_metrics",
        "admin_app_restart",
    }
    manager_endpoints = {
        "standard_set_new", "standard_set_view", "standard_set_create",
        "standard_set_update", "standard_set_apply", "standard_set_delete",
        "club_manage",
        "branding_save", "branding_reset", "club_settings_save",
        "invitation_create", "invitation_cancel",
        "club_manage_approve",
        "club_manage_deny",
        "club_manage_set_role",
        "club_manage_remove",
        "club_manage_set_scope",
    }
    owner_only_endpoints = {
        "orphan_results_preview",
        "current_season_archive",
        "current_season_archive_history",
        "current_season_archive_restore",
    }
    coach_only_endpoints = {
        "account_settings", "account_profile_save", "account_password_save",
        "account_email_request", "account_email_cancel",
        "coach_dashboard",
        "import_upload",
        "share_links",
        "share_link_revoke",
        "api_share_links_create",
        "manual_personal_best_update",
    }
    scoped_view_endpoints = {
        "index",
        "results_page",
        "spreadsheet",
        "spreadsheet_current_view_export",
        "spreadsheet_meet_export",
        "manual_personal_best_update",
        "relays",
        "help",
        "roster_page",
    }
    scoped_share_endpoints = {
        "share_links",
        "share_link_revoke",
        "api_share_links_create",
    }
    scoped_upload_endpoints = {
        "import_jobs_page",
        "import_upload",
        "import_upload_review",
        "submission_create",
        "submission_list",
        "submission_get",
        "submission_review_get",
        "submission_confirm",
        "submissions_confirm",
        "submission_action_post",
    }
    scoped_meet_endpoints = {
        "meet_api_list",
        "meet_api_get",
        "planned_meets",
        "planned_meet_create",
        "planned_meet_detail",
        "planned_meet_update",
        "planned_meet_delete",
        "roster_swimmer_create",
        "roster_swimmer_update",
        "roster_swimmer_remove",
        "roster_swimmers_remove_selected",
        "roster_import",
        "current_season_setup",
        "current_season_setup_save",
        "current_season_edit",
        "current_season_edit_save",
        "spreadsheet_meet_entries_update",
        "spreadsheet_entry_changes",
    }
    parent_results_endpoints = {"index", "results_page", "help"}
    parent_spreadsheet_endpoints = {"spreadsheet", "help"}

    def _limit(
        limit_value: str, *, methods: list[str] | None = None
    ) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
        if limiter is None:
            return lambda func: func
        return limiter.limit(limit_value, methods=methods)

    def unauthorized_response() -> Response | tuple[Response, int]:
        if "/api/" in request.path:
            return jsonify({"error": "Authentication required"}), 401
        next_target = request.full_path if request.query_string else request.path
        return redirect(url_for("login", next=next_target))

    def club_specific_url_required_response() -> Response | tuple[Response, int]:
        if request.path.startswith("/api/"):
            return jsonify({"error": "Club-specific URL required"}), 404
        return redirect(url_for("index"))

    def has_explicit_club_slug() -> bool:
        return bool(request.environ.get("swimresults.club_slug"))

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

    def parent_scope_allows_endpoint(
        permissions: dict[str, Any], endpoint: str
    ) -> bool:
        scope = permissions["scope"]
        if scope == parent_share_scope_results_page:
            return endpoint in parent_results_endpoints
        if scope in {
            parent_share_scope_spreadsheet,
            parent_share_scope_spreadsheet_group,
        }:
            return endpoint in parent_spreadsheet_endpoints
        return False

    def get_parent_session_permissions() -> dict[str, Any] | None:
        if effective_auth_role() != "parent":
            return None
        if is_family_preview():
            preview = session["family_preview"]
            if preview.get("club_slug") != current_tenant().slug:
                return None
            share_link_id = preview.get("share_link_id")
        else:
            if not session_matches_current_tenant():
                return None
            share_link_id = session.get("share_link_id")
        if not isinstance(share_link_id, int):
            return None
        row = fetch_share_link_by_id(get_results_db(), share_link_id)
        if row is None or not is_share_link_active(row):
            if not is_family_preview():
                session.clear()
            return None
        if not is_family_preview():
            session["parent_link_expires_at"] = row["expires_at"]
        g.verified_rate_limit_link = share_link_id
        return build_parent_permissions(row)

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
                "coach_can_view": False,
                "coach_can_share": False,
                "coach_can_upload": False,
                "coach_can_manage_meets": False,
                "coach_email": "",
                "current_club_name": "Swimresults",
                "current_club_short_name": "Swim",
                "csrf_token": get_or_create_csrf_token(),
                "parent_share_scope": "",
                "parent_group_swimmer_names": [],
                "parent_group_swimmer_more_count": 0,
                "club_url_prefix": "",
                "current_season_configured": False,
                "current_season_id": current_season_id(),
                "current_season_label": current_season_defaults()["season_label"],
                "share_expiration_options": SHARE_EXPIRATION_OPTIONS,
            }

        raw_role = effective_auth_role()
        family_permissions = g.get("parent_permissions") or get_parent_session_permissions() or {}
        if raw_role == "admin":
            role = "admin"
        elif raw_role and (is_family_preview() or session.get("tenant_slug") == tenant.slug):
            role = raw_role
        else:
            role = ""
        parent_group_swimmer_names: list[str] = []
        parent_group_swimmer_more_count = 0
        if (
            role == "parent"
            and family_permissions.get("scope")
            == parent_share_scope_spreadsheet_group
        ):
            allowed_season_id = family_permissions.get("allowed_season_id")
            allowed_gender = str(family_permissions.get("allowed_gender") or "")
            allowed_age_group = str(family_permissions.get("allowed_age_group") or "")
            if (
                isinstance(allowed_season_id, int)
                and allowed_gender in {"M", "F"}
                and allowed_age_group
            ):
                names = fetch_parent_group_swimmer_names(
                    get_results_db(),
                    season_id=allowed_season_id,
                    gender=allowed_gender,
                    age_group=allowed_age_group,
                )
                parent_group_swimmer_names = names[:3]
                parent_group_swimmer_more_count = max(
                    0, len(names) - len(parent_group_swimmer_names)
                )
        admin_account_role = str(session.get("admin_account_role") or "")
        coach_account_role = str(session.get("coach_account_role") or "")
        is_owner = (role == "admin" and admin_account_role == "owner") or (
            role == "coach" and coach_account_role == "owner"
        )
        is_club_admin = role == "admin" or (
            role == "coach" and coach_account_role in {"admin", "owner"}
        )
        coach_scope = get_coach_scope_permissions() or {}
        current_roster = fetch_season_roster(
            get_results_db(),
            current_season_id(),
            current_course_type(),
        )
        registry = current_app.config.get("TENANT_REGISTRY")
        admin_navigation_clubs = []
        if role == "admin" and registry is not None:
            admin_navigation_clubs = [
                {
                    "name": navigation_tenant.display_name,
                    "slug": navigation_tenant.slug,
                    "club_url": f"/club/{navigation_tenant.slug}/",
                }
                for navigation_tenant in registry.all()
            ]
        from swimresults.clubs.branding.service import branding_profile
        branding = branding_profile(get_results_db())
        account_id = session.get("coach_account_id")
        account = fetch_coach_account_by_id(get_results_db(), account_id) if role in {"coach", "admin"} and isinstance(account_id, int) else None
        return {
            "signed_in_account": account,
            "account_settings_url": f"/club/{account['club_slug']}/account" if account else "",
            "branding": branding if has_explicit_club_slug() else None,
            "auth_role": role,
            "is_coach": role in {"coach", "admin"},
            "is_admin": role == "admin",
            "is_owner": is_owner,
            "is_club_admin": is_club_admin,
            "coach_can_view": is_club_admin or bool(coach_scope.get("can_view", True)),
            "coach_can_share": is_club_admin
            or bool(coach_scope.get("can_share", True)),
            "coach_can_upload": is_club_admin
            or bool(coach_scope.get("can_upload", True)),
            "coach_can_manage_meets": is_club_admin
            or bool(coach_scope.get("can_manage_meets", True)),
            "is_parent": role == "parent",
            "show_nav": role in {"coach", "admin", "parent"},
            "coach_email": session.get("coach_email", ""),
            "admin_email": session.get("admin_email", ""),
            "current_club_name": branding.display_name,
            "current_club_short_name": branding.short_name,
            "csrf_token": get_or_create_csrf_token(),
            "parent_share_scope": family_permissions.get("scope", ""),
            "family_preview": is_family_preview(),
            "parent_group_swimmer_names": parent_group_swimmer_names,
            "parent_group_swimmer_more_count": parent_group_swimmer_more_count,
            "coach_scope": coach_scope,
            "admin_navigation_clubs": admin_navigation_clubs,
            "club_url_prefix": f"/club/{tenant.slug}"
            if has_explicit_club_slug()
            else "",
            "current_season_configured": current_roster is not None,
            "current_season_id": current_season_id(),
            "current_season_label": current_season_defaults()["season_label"],
            "share_expiration_options": SHARE_EXPIRATION_OPTIONS,
        }

    def find_admin_account_by_email(email: str) -> dict[str, Any] | None:
        registry = current_app.config.get("TENANT_REGISTRY")
        if registry is None:
            return None
        for tenant in registry.all():
            candidate = fetch_coach_account_by_email(
                get_results_db(),
                email=email,
                club_slug=tenant.slug,
            )
            if candidate is not None:
                return candidate
        return None

    def validate_and_refresh_account() -> bool:
        role = session.get("auth_role")
        if role == "coach":
            account_id = session.get("coach_account_id")
            if isinstance(account_id, int):
                account = fetch_coach_account_by_id(get_results_db(), account_id)
            else:
                account = fetch_coach_account_by_email(
                    get_results_db(),
                    email=str(session.get("coach_email") or ""),
                    club_slug=str(session.get("tenant_slug") or ""),
                )
            if account and int(session.get("auth_revision", 0)) != account.get("auth_revision", 0):
                return False
            return apply_coach_account_to_session(
                session, account, age_groups=scope_age_groups
            )
        if role == "admin":
            source = str(session.get("admin_auth_source") or "")
            file_emails = admin_login_file_emails()
            normalized_file_emails = {str(item).strip().lower() for item in file_emails}
            admin_email = str(session.get("admin_email") or "").strip().lower()
            if source == "file" or (
                not source and admin_email in normalized_file_emails
            ):
                account_id = session.get("coach_account_id")
                account = fetch_coach_account_by_id(get_results_db(), account_id) if isinstance(account_id, int) else None
                if account and int(session.get("auth_revision", 0)) != account.get("auth_revision", 0):
                    return False
                return apply_file_admin_to_session(
                    session, allowed_emails=normalized_file_emails
                )
            account_id = session.get("coach_account_id")
            if isinstance(account_id, int):
                account = fetch_coach_account_by_id(get_results_db(), account_id)
            else:
                account = find_admin_account_by_email(admin_email)
            if account and int(session.get("auth_revision", 0)) != account.get("auth_revision", 0):
                return False
            return apply_database_owner_to_session(session, account)
        return True

    def refresh_authenticated_session() -> bool:
        if not validate_and_refresh_account():
            return False
        if session.get("auth_role") == "admin" and session.get("admin_auth_source") == "file":
            g.verified_rate_limit_account = f"file:{session['admin_email'].strip().lower()}"
        elif isinstance(account_id := session.get("coach_account_id"), int):
            g.verified_rate_limit_account = account_id
        return True

    def authorize_request() -> Response | tuple[Response, int] | None:
        # Let Flask handle unmatched routes via the 404 errorhandler — the
        # 404 page must render for unauthenticated visitors too, not get
        # redirected to /login.
        if request.endpoint is None:
            return None
        endpoint = request.endpoint or ""
        if endpoint not in club_optional_endpoints and not has_explicit_club_slug():
            return club_specific_url_required_response()
        if endpoint in {"static", "demo"}:
            return None
        if is_family_preview():
            if not refresh_authenticated_session():
                session.clear()
                return unauthorized_response()
            if endpoint == "family_preview_return":
                return None
            if endpoint not in {"share_access", "logout", "static", "health", "robots_txt", "branding_logo"}:
                permissions = get_parent_session_permissions()
                if permissions is None:
                    return render_template("family_preview_unavailable.html"), 403
                g.parent_permissions = permissions
                if request.method != "GET" or (
                    endpoint != "query" and not parent_scope_allows_endpoint(permissions, endpoint)
                ):
                    return forbidden_response()
                return None
        if endpoint == "family_preview_return" and session.get("auth_role") in {"coach", "admin"}:
            if refresh_authenticated_session():
                return None
            session.clear()
            return unauthorized_response()
        if endpoint == "index" and session.get("auth_role") == "parent" and has_explicit_club_slug():
            permissions = get_parent_session_permissions()
            if permissions is None:
                session.clear()
                return unauthorized_response()
            g.parent_permissions = permissions
            if not parent_scope_allows_endpoint(permissions, endpoint):
                return forbidden_response()
        if endpoint in public_endpoints:
            if endpoint in {"index", "login", "entry_signup"} and session.get(
                "auth_role"
            ) in {"coach", "admin"}:
                if not refresh_authenticated_session():
                    session.clear()
            return None
        if (
            session.get("auth_role") in {"coach", "admin"}
            and not refresh_authenticated_session()
        ):
            record_audit_event(
                "auth.session_revoked",
                "Session access was revoked because the account no longer has its recorded privileges.",
                category="authentication",
                level="warning",
                status_code=401,
            )
            session.clear()
        if endpoint == "query":
            if is_coach_session():
                g.coach_scope = get_coach_scope_permissions()
                return None
            parent_permissions = get_parent_session_permissions()
            if parent_permissions is not None:
                g.parent_permissions = parent_permissions
                return None
            if session.get("auth_role") == "coach":
                return forbidden_response()
            return unauthorized_response()
        if endpoint in admin_only_endpoints:
            if is_admin_session():
                return None
            if "/api/" in request.path:
                return jsonify({"error": "Admin authentication required"}), 401
            return redirect(
                url_for(
                    "admin_login",
                    next=request.full_path if request.query_string else request.path,
                )
            )
        if endpoint in owner_only_endpoints:
            if is_any_owner_session():
                return None
            if session.get("auth_role") in {"coach", "admin"}:
                return forbidden_response()
            return unauthorized_response()
        if endpoint in manager_endpoints:
            if is_admin_session() or is_club_admin_session():
                return None
            if session.get("auth_role") in {"coach", "admin"} or get_parent_session_permissions() is not None:
                if "/api/" in request.path:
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

    @app.before_request
    def enforce_authentication() -> Response | tuple[Response, int] | None:
        auth_response = authorize_request()
        if request_limits is not None:
            limited = request_limits.check_request()
            if limited is not None:
                return limited
        return auth_response

    from swimresults.access.accounts_web import register_account_routes

    register_account_routes(app, limiter=limiter)

    from swimresults.access.family_web import register_family_routes

    register_family_routes(app, limiter=limiter)

    @app.route("/help")
    def help() -> str:
        return render_template("help.html")


def register_entry_routes(app, *, limiter=None):
    from swimresults.access.context import scope_age_groups
    from swimresults.clubs.repository import list_clubs
    from swimresults.access.repository import fetch_login_accounts_by_email
    from swimresults.access.service import (
        is_bounded_auth_password,
        is_safe_next_path,
        verify_coach_password_hash,
    )
    from swimresults.access.session_security import apply_coach_account_to_session

    login_rate_limit = str(app.config.get("LOGIN_RATE_LIMIT", "10/minute"))
    pending_ids_key = "pending_login_account_ids"
    pending_email_key = "pending_login_email"
    pending_next_key = "pending_login_next"
    pending_created_key = "pending_login_created_at"

    def clear_pending_login() -> None:
        for key in (
            pending_ids_key,
            pending_email_key,
            pending_next_key,
            pending_created_key,
        ):
            session.pop(key, None)

    def requested_club_slug(next_target: str) -> str:
        if not is_safe_next_path(next_target):
            return ""
        parts = next_target.split("/", 4)
        if len(parts) >= 4 and parts[1] == "club":
            return parts[2].strip().lower()
        return ""

    def public_account_choices(accounts: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [
            {
                "coach_account_id": int(account["coach_account_id"]),
                "club_slug": str(account["club_slug"]),
                "club_display_name": str(account["club_display_name"]),
            }
            for account in accounts
        ]

    def finish_login(account: dict[str, Any], next_target: str) -> Response:
        club_slug = str(account.get("club_slug") or "").strip().lower()
        session.clear()
        session.permanent = True
        session["auth_role"] = "coach"
        if not apply_coach_account_to_session(
            session,
            account,
            age_groups=scope_age_groups,
        ):
            session.clear()
            return redirect(url_for("login"))
        record_audit_event(
            "auth.coach_login",
            f"Coach signed in to {club_slug}.",
            category="authentication",
            club_slug=club_slug,
        )
        club_prefix = f"/club/{club_slug}/"
        if is_safe_next_path(next_target) and next_target.startswith(club_prefix):
            return redirect(next_target)
        return redirect(club_prefix)

    def login_entry() -> str | Response | tuple[str, int]:
        if session.get("auth_role") in {"coach", "admin"}:
            if session["auth_role"] == "admin":
                return redirect("/admin/")
            tenant_slug = str(session.get("tenant_slug") or "")
            return redirect(f"/club/{tenant_slug}/" if tenant_slug else "/")

        if request.args.get("restart"):
            clear_pending_login()

        email = request.args.get("email", "").strip().lower()[:254]
        next_target = request.args.get("next", "")
        error = ""
        message = ""
        if request.args.get("registered"):
            message = (
                "Signup received. Check your inbox for a verification email — "
                "click the link to confirm your address. After verifying, you'll "
                "have read-only access until an admin grants full permissions."
            )
        elif request.args.get("verified"):
            message = (
                "Email verified. You can now sign in with read-only access. An "
                "admin will review your account to grant full permissions."
            )
        elif request.args.get("email_changed"):
            message = "Email changed. Sign in with your new address."
        elif request.args.get("password_reset"):
            message = "Password updated. Sign in with your new password."

        if request.method == "POST":
            if not is_valid_csrf_request(enabled=app.config.get("CSRF_ENABLED", True)):
                return render_template(
                    "login.html",
                    default_email=request.form.get("email", "").strip().lower(),
                    next_target=request.form.get("next", ""),
                    message=message,
                    error="Invalid request token.",
                ), 400

            selected_id = request.form.get("account_id", "").strip()
            if selected_id:
                pending_ids = session.get(pending_ids_key)
                pending_email = str(session.get(pending_email_key) or "")
                pending_next = str(session.get(pending_next_key) or "")
                try:
                    pending_age = time() - float(session.get(pending_created_key) or 0)
                except (TypeError, ValueError):
                    pending_age = float("inf")
                try:
                    account_id = int(selected_id)
                except ValueError:
                    account_id = 0
                accounts = fetch_login_accounts_by_email(
                    get_results_db(), email=pending_email
                )
                account = next(
                    (
                        candidate
                        for candidate in accounts
                        if 0 <= pending_age <= 300
                        and isinstance(pending_ids, list)
                        and account_id in pending_ids
                        and int(candidate["coach_account_id"]) == account_id
                    ),
                    None,
                )
                clear_pending_login()
                if account is not None:
                    return finish_login(account, pending_next)
                error = "Your account choice expired. Sign in again."
            else:
                clear_pending_login()
                email = request.form.get("email", "").strip().lower()
                password = request.form.get("password", "")
                next_target = request.form.get("next", "")
                credentials_valid = is_valid_auth_email(
                    email
                ) and is_bounded_auth_password(password)
                accounts = (
                    fetch_login_accounts_by_email(get_results_db(), email=email)
                    if credentials_valid
                    else []
                )
                target_club = requested_club_slug(next_target)
                if target_club:
                    accounts = [
                        account
                        for account in accounts
                        if str(account.get("club_slug") or "") == target_club
                    ]
                password_matches = [
                    account
                    for account in accounts
                    if verify_coach_password_hash(
                        str(account.get("password_hash") or ""), password
                    )
                ]
                eligible = [
                    account
                    for account in password_matches
                    if bool(account.get("is_active"))
                    or bool(account.get("email_verified_at"))
                ]
                if len(eligible) == 1:
                    return finish_login(eligible[0], next_target)
                if len(eligible) > 1:
                    session[pending_ids_key] = [
                        int(account["coach_account_id"]) for account in eligible
                    ]
                    session[pending_email_key] = email
                    session[pending_created_key] = time()
                    session[pending_next_key] = (
                        next_target if is_safe_next_path(next_target) else ""
                    )
                    return render_template(
                        "login_account_choice.html",
                        account_choices=public_account_choices(eligible),
                    )
                if password_matches and all(
                    not account.get("email_verified_at")
                    for account in password_matches
                ):
                    error = (
                        "Email not verified. Check your inbox for the verification "
                        "link, or contact an admin."
                    )
                else:
                    error = "Invalid coach credentials."

        return render_template(
            "login.html",
            default_email=email,
            next_target=next_target,
            message=message,
            error=error,
        )

    if limiter:
        login_entry = limiter.limit(login_rate_limit, methods=["POST"])(login_entry)
    app.add_url_rule("/login", "login", login_entry, methods=["GET", "POST"])

    @app.get("/signup")
    def entry_signup():
        return render_template("entry_signup.html", clubs=list_clubs(get_results_db()))

    @app.get("/forgot-password")
    def entry_recovery():
        return render_template("entry_signup.html", clubs=list_clubs(get_results_db()), recovery=True)
