from __future__ import annotations

import secrets
from datetime import UTC, datetime, timedelta
from typing import Any, Callable

from flask import Flask, Response, current_app, g, jsonify, redirect, render_template, request, session, url_for
from werkzeug.security import generate_password_hash

from infra.request_db import current_tenant, get_results_db


def register_auth_routes(
    app: Flask,
    *,
    coach_login_email: str,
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
    verify_coach_credentials_fn: Callable[[str, str], bool],
    verify_coach_password_hash_fn: Callable[[str, str], bool],
    fetch_coach_account_by_email_fn: Callable[..., dict[str, Any] | None],
    create_coach_account_fn: Callable[..., int],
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
    share_access_rate_limit: str = "20/minute",
    csrf_enabled: bool = True,
) -> None:
    public_endpoints = {"index", "login", "signup", "logout", "share_access", "health", "static"}
    club_optional_endpoints = {"index", "health", "static", "logout"}
    coach_only_endpoints = {"hy3_upload", "hy3_import", "share_links", "share_link_revoke", "api_share_links_create"}
    parent_results_endpoints = {"index", "results_page", "swimmers", "swimmer_detail", "national_standards", "help"}
    parent_spreadsheet_endpoints = {"spreadsheet", "spreadsheet_options", "spreadsheet_data", "national_standards", "help"}

    def _limit(limit_value: str, *, methods: list[str] | None = None) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
        if limiter is None:
            return lambda func: func
        return limiter.limit(limit_value, methods=methods)

    def get_or_create_csrf_token() -> str:
        token = session.get("csrf_token")
        if isinstance(token, str) and token:
            return token
        token = secrets.token_urlsafe(32)
        session["csrf_token"] = token
        return token

    def is_valid_csrf() -> bool:
        if not csrf_enabled:
            return True
        expected = session.get("csrf_token")
        payload = request.get_json(silent=True) or {}
        provided = (
            request.form.get("csrf_token", "")
            or request.headers.get("X-CSRF-Token", "")
            or str(payload.get("csrf_token", ""))
        )
        if not isinstance(expected, str) or not expected:
            return False
        if not provided:
            return False
        return secrets.compare_digest(expected, provided)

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
            return jsonify({"error": "Forbidden"}), 403
        return Response("Forbidden", status=403)

    def club_specific_url_required_response() -> Response | tuple[Response, int]:
        if request.path.startswith("/api/"):
            return jsonify({"error": "Club-specific URL required"}), 404
        return redirect(url_for("index"))

    def has_explicit_club_slug() -> bool:
        return bool(request.environ.get("swimresults.club_slug"))

    def apply_session_tenant_to_bare_api_request() -> bool:
        if has_explicit_club_slug() or not request.path.startswith("/api/"):
            return True
        tenant_slug = session.get("tenant_slug")
        if not isinstance(tenant_slug, str) or not tenant_slug:
            return False
        registry = current_app.config.get("TENANT_REGISTRY")
        if registry is None or registry.lookup(tenant_slug) is None:
            return False
        request.environ["swimresults.club_slug"] = tenant_slug
        script_name = str(request.environ.get("SCRIPT_NAME") or "")
        club_script_name = f"/club/{tenant_slug}"
        if not script_name.endswith(club_script_name):
            request.environ["SCRIPT_NAME"] = f"{script_name}{club_script_name}"
        return True

    def session_matches_current_tenant() -> bool:
        return session.get("tenant_slug") == current_tenant().slug

    def is_coach_session() -> bool:
        return session.get("auth_role") == "coach" and session_matches_current_tenant()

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
        raw_role = session.get("auth_role")
        role = raw_role if session_matches_current_tenant() else ""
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
        return {
            "auth_role": role,
            "is_coach": role == "coach",
            "is_parent": role == "parent",
            "show_nav": role in {"coach", "parent"},
            "coach_email": session.get("coach_email", ""),
            "current_club_name": current_tenant().display_name,
            "current_club_short_name": current_tenant().slug.upper(),
            "csrf_token": get_or_create_csrf_token(),
            "parent_share_scope": session.get("parent_share_scope", ""),
            "parent_group_swimmer_names": parent_group_swimmer_names,
            "parent_group_swimmer_more_count": parent_group_swimmer_more_count,
        }

    def club_slug_for_email(email: str) -> str | None:
        cleaned = email.strip().lower()
        if "@" not in cleaned:
            return None
        domain = cleaned.rsplit("@", 1)[-1]
        return coach_email_domain_map.get(domain)

    def domain_rules_label() -> str:
        domains = sorted(coach_email_domain_map.keys())
        return ", ".join(f"@{item}" for item in domains)

    @app.before_request
    def enforce_authentication() -> Response | tuple[Response, int] | None:
        endpoint = request.endpoint or ""
        if not apply_session_tenant_to_bare_api_request():
            return unauthorized_response()
        if endpoint not in club_optional_endpoints and not has_explicit_club_slug():
            return club_specific_url_required_response()
        if endpoint in public_endpoints:
            return None
        if is_coach_session():
            return None
        parent_permissions = get_parent_session_permissions()
        if parent_permissions is not None:
            g.parent_permissions = parent_permissions
            if endpoint in coach_only_endpoints or request.method != "GET":
                return forbidden_response()
            if not parent_scope_allows_endpoint(parent_permissions, endpoint):
                return forbidden_response()
            return None
        session.clear()
        return unauthorized_response()

    @app.route("/login", methods=["GET", "POST"])
    @_limit(login_rate_limit, methods=["POST"])
    def login() -> str | Response:
        if session.get("auth_role") in {"coach", "parent"} and not session_matches_current_tenant():
            session.clear()
        if is_coach_session():
            return redirect(url_for("index"))

        error = ""
        message = ""
        next_target = request.args.get("next", "")
        registered = request.args.get("registered", "")
        if registered:
            message = "Signup completed. Sign in with your new coach account."
        if request.method == "POST":
            if not is_valid_csrf():
                return render_template(
                    "login.html",
                    error="Invalid request token.",
                    message=message,
                    next_target=next_target,
                    default_email=coach_login_email,
                ), 400
            email = request.form.get("email", "").strip().lower()
            password = request.form.get("password", "")
            next_target = request.form.get("next", "")
            tenant_slug = current_tenant().slug
            account = fetch_coach_account_by_email_fn(get_results_db(), email=email, club_slug=tenant_slug)
            account_ok = bool(
                account
                and bool(account.get("is_active"))
                and verify_coach_password_hash_fn(str(account.get("password_hash") or ""), password)
            )
            if account_ok or verify_coach_credentials_fn(email, password):
                session.clear()
                session.permanent = True
                session["auth_role"] = "coach"
                session["coach_email"] = email
                session["tenant_slug"] = tenant_slug
                if is_safe_next_path_fn(next_target):
                    return redirect(next_target)
                return redirect(url_for("index"))
            error = "Invalid coach credentials."

        return render_template(
            "login.html",
            error=error,
            message=message,
            next_target=next_target,
            default_email=coach_login_email,
        )

    @app.route("/signup", methods=["GET", "POST"])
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

            if mapped_slug is None:
                error = f"Use a club email address: {allowed_domains}."
            elif mapped_slug != tenant.slug:
                error = f"Email domain does not match this club. Use /club/{mapped_slug}/signup."
            elif len(password) < 10:
                error = "Password must be at least 10 characters."
            elif password != confirm_password:
                error = "Passwords do not match."
            else:
                existing = fetch_coach_account_by_email_fn(get_results_db(), email=email, club_slug=tenant.slug)
                if existing is not None:
                    error = "A coach account with this email already exists for this club."

            if not error:
                create_coach_account_fn(
                    get_results_db(),
                    email=email,
                    club_slug=tenant.slug,
                    password_hash=generate_password_hash(password),
                    created_at=datetime.now(UTC).isoformat(),
                )
                return redirect(url_for("login", registered="1", next=""))

        return render_template(
            "signup.html",
            error=error,
            club_slug=tenant.slug,
            club_name=tenant.display_name,
            allowed_domains=allowed_domains,
        )

    @app.route("/logout", methods=["GET", "POST"])
    def logout() -> Response:
        session.clear()
        return redirect(url_for("login"))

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

        token = secrets.token_urlsafe(32)
        now = datetime.now(UTC)
        create_share_link_fn(
            connection,
            token_hash=hash_share_token_fn(token),
            token_plaintext=token,
            label=label,
            created_by=session.get("coach_email", coach_login_email),
            created_at=now.isoformat(),
            expires_at=(now + timedelta(hours=expires_hours)).isoformat(),
            share_scope=share_scope,
            allowed_season_id=allowed_season_id,
            allowed_gender=allowed_gender,
            allowed_age_group=allowed_age_group,
        )
        link_path = url_for("share_access", token=token)
        club_prefix = f"/club/{current_tenant().slug}"
        if not link_path.startswith(f"{club_prefix}/"):
            link_path = f"{club_prefix}{link_path}"
        return f"{request.url_root.rstrip('/')}{link_path}", ""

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
        club_prefix = f"/club/{current_tenant().slug}"
        for row in rows:
            row["is_active"] = bool(not row["revoked_at"] and not is_expired_fn(row["expires_at"]))
            row["scope_label"] = parent_share_scope_label_fn(row.get("share_scope"))
            row["created_at_display"] = format_datetime_label(row.get("created_at"))
            row["expires_at_display"] = format_datetime_label(row.get("expires_at"))
            token_plaintext = str(row.get("token_plaintext") or "").strip()
            if token_plaintext:
                share_path = url_for("share_access", token=token_plaintext)
                if not share_path.startswith(f"{club_prefix}/"):
                    share_path = f"{club_prefix}{share_path}"
                row["share_link_url"] = f"{request.url_root.rstrip('/')}{share_path}"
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

        payload = request.get_json(silent=True) or {}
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
        revoke_share_link_fn(get_results_db(), share_link_id, revoked_at=datetime.now(UTC).isoformat())
        return redirect(url_for("share_links"))

    @app.route("/help")
    def help() -> str:
        return render_template("help.html")
