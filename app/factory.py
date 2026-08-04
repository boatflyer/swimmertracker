from __future__ import annotations

import argparse
import logging
import os
import socket
import sqlite3
import threading
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.error import URLError
from urllib.request import urlopen

from flask import Flask, Response, g, render_template, request
from werkzeug.exceptions import HTTPException

try:
    from flask_limiter import Limiter
except ImportError:  # pragma: no cover - dependency is expected in deployed environments
    Limiter = None

from auth.admin_login import (
    admin_login_file_emails,
    admin_login_password_hash,
    verify_admin_credentials,
)
from analysis.service import build_swimmer_analysis
from analysis.web import register_analysis_routes
from adminpanel.web import register_adminpanel_routes
from auth.repository import (
    consume_email_verification_token,
    create_coach_account,
    create_email_verification_token,
    create_password_reset_token,
    create_share_link,
    delete_coach_account,
    fetch_coach_account_by_email,
    fetch_coach_account_by_id,
    fetch_password_reset_token,
    fetch_share_link_by_id,
    fetch_share_link_by_token_hash,
    increment_share_link_usage,
    init_auth_db,
    list_coach_accounts,
    list_coach_accounts_by_club,
    list_share_links,
    mark_coach_email_verified,
    reset_password_with_token,
    revoke_share_link,
    set_coach_account_active,
    set_coach_account_role,
    set_coach_account_scope,
    upsert_owner_account,
)
from notifications.email import send_password_reset_email, send_verification_email
from auth.service import (
    build_parent_permissions,
    can_activate_share_link,
    hash_share_token,
    is_expired,
    is_safe_next_path,
    is_share_link_active,
    normalize_parent_share_scope,
    parent_share_scope_label,
    share_link_landing_path,
    verify_coach_password_hash,
)
from auth.web import register_auth_routes
from auditlog.service import configure_audit_defaults, record_audit_event
from clubs.repository import list_clubs as list_persisted_clubs, seed_clubs
from clubs.service import coach_email_domain_map, tenant_registry_from_rows
from dashboard.repository import fetch_dashboard_snapshot
from dashboard.service import build_dashboard_summary
from dashboard.web import register_dashboard_routes
from exports.web import register_export_routes
from hy3.service import hy3_display_name, hy3_summary_counts, save_uploaded_hy3_files
from hy3.web import register_hy3_routes
from meets.repository import (
    create_planned_meet,
    delete_planned_meet,
    fetch_planned_meet,
    list_meet_attendance,
    list_planned_meets,
    replace_attendance_statuses,
    update_planned_meet,
)
from meets.service import build_meet_entry_sheet, save_meet_entries, save_meet_events
from meets.web import register_meet_routes
from infra.bootstrap import configure_runtime_app, load_env_file
from infra.club_routing import ClubPathPrefixMiddleware
from infra.database import connect_hy3_db as infra_connect_hy3_db
from infra.database import connect_results_db as infra_connect_results_db
from infra.database import migrate_hy3_tables
from infra.health import register_health_routes
from infra.request_db import register_db_teardown
from intake.fmc import init_db as init_results_db
from intake.hy3tosqlite import (
    fetch_import_rows,
    fetch_member_records,
    fetch_member_summaries,
    import_hy3_paths,
    init_db as init_hy3_db,
)
from shared.constants import (
    AGE_GROUPS,
    PARENT_SHARE_SCOPE_RESULTS_PAGE,
    PARENT_SHARE_SCOPE_SPREADSHEET,
    PARENT_SHARE_SCOPE_SPREADSHEET_GROUP,
    SHARE_LINK_DEFAULT_HOURS,
    SHARE_LINK_DEFAULT_LABEL,
)
from shared.web_security import request_client_ip, safe_request_path, trust_proxy_headers_enabled
from shared.time_utils import age_group_bounds, season_label
from standards.loader import ensure_standards_db, set_active_standards_db_path
from standards.service import national_standards_payload
from standards.web import register_standards_routes
from relays.service import build_relay_payload
from relays.web import register_relays_routes
from spreadsheet.web import register_spreadsheet_routes
from swimmers.web import register_swimmer_routes
from swimmers.roster_import import import_roster_profiles
from swimmers.service import create_manual_swimmer, roster_swimmers, update_roster_swimmer

from .compat import available_seasons, build_spreadsheet_payload, fetch_swimmer_detail, fetch_swimmer_summaries
from .tenants import Tenant, TenantRegistry


DEFAULT_DB_PATH = Path("results/swimresults.sqlite")
DEFAULT_HY3_DB_PATH = Path("results/swimresults.sqlite")
DEFAULT_STANDARDS_DB_PATH = Path("standards/standards.sqlite")
PROJECT_ROOT = Path(__file__).resolve().parents[1]



def connect_results_db(
    db_path: Path,
    *,
    club_slug: str | None = None,
    bootstrap_from_legacy: bool = True,
) -> sqlite3.Connection:
    return infra_connect_results_db(
        db_path,
        init_results_db_fn=init_results_db,
        init_auth_db_fn=init_auth_db,
        init_hy3_db_fn=init_hy3_db,
        run_hy3_migrations=False,
        club_slug=club_slug,
        bootstrap_from_legacy=bootstrap_from_legacy,
    )


def connect_hy3_db(
    db_path: Path,
    *,
    club_slug: str | None = None,
    bootstrap_from_legacy: bool = True,
) -> sqlite3.Connection:
    return infra_connect_hy3_db(
        db_path,
        init_hy3_db_fn=init_hy3_db,
        run_hy3_migrations=True,
        club_slug=club_slug,
        bootstrap_from_legacy=bootstrap_from_legacy,
    )


def _normalize_tenant_slug(value: str) -> str:
    cleaned = "".join(ch if (ch.isalnum() or ch in {"_", "-"}) else "_" for ch in value.strip().lower())
    cleaned = cleaned.replace("-", "_").strip("_")
    return cleaned or "default"


def _build_tenant_registry(
    *,
    db_path: Path,
    hy3_db_path: Path,
    standards_db_path: Path,
) -> TenantRegistry:
    def team_codes_for_slug(slug: str) -> frozenset[str]:
        normalized = _normalize_tenant_slug(slug)
        defaults: dict[str, frozenset[str]] = {
            "fmc": frozenset({"FMC", "ILFMC"}),
            "rise": frozenset({"RISE", "RAC", "ILRAC"}),
        }
        return defaults.get(normalized, frozenset({normalized.upper()}))

    default_slug = _normalize_tenant_slug(os.getenv("SWIMRESULTS_DEFAULT_TENANT", "fmc"))
    default_label = os.getenv("SWIMRESULTS_DEFAULT_TENANT_LABEL", "FMC Swim")

    default_tenant = Tenant(
        slug=default_slug,
        display_name=default_label,
        results_db_path=db_path,
        hy3_db_path=hy3_db_path,
        standards_db_path=standards_db_path,
        team_codes=team_codes_for_slug(default_slug),
        namespace_slug=default_slug,
        coach_email_domains=frozenset({"fmcaquatic.com"}) if default_slug == "fmc" else frozenset(),
    )

    raw = os.getenv("SWIMRESULTS_CLUBS", "").strip()
    if not raw:
        fallback_rise = Tenant(
            slug="rise",
            display_name="Rise Aquatic Club",
            results_db_path=db_path,
            hy3_db_path=hy3_db_path,
            standards_db_path=standards_db_path,
            team_codes=team_codes_for_slug("rise"),
            namespace_slug="rise",
            coach_email_domains=frozenset({"riseaquaticclub.com"}),
        )
        if fallback_rise.slug == default_tenant.slug:
            return TenantRegistry(default=default_tenant)
        return TenantRegistry(default=default_tenant, others=[fallback_rise])

    others: list[Tenant] = []
    for item in raw.split(","):
        entry = item.strip()
        if not entry:
            continue
        if ":" in entry:
            slug_raw, label_raw = entry.split(":", 1)
            slug = _normalize_tenant_slug(slug_raw)
            label = label_raw.strip() or slug.upper()
        else:
            slug = _normalize_tenant_slug(entry)
            label = slug.upper()

        tenant = Tenant(
            slug=slug,
            display_name=label,
            results_db_path=db_path,
            hy3_db_path=hy3_db_path,
            standards_db_path=standards_db_path,
            team_codes=team_codes_for_slug(slug),
            namespace_slug=slug,
            coach_email_domains=frozenset(
                domain for domain, mapped_slug in _configured_email_domain_map().items() if mapped_slug == slug
            ),
        )
        if slug == default_tenant.slug:
            default_tenant = tenant
        else:
            others.append(tenant)

    return TenantRegistry(default=default_tenant, others=others)


def _build_coach_email_domain_map(registry: TenantRegistry) -> dict[str, str]:
    default_mapping = {
        "fmcaquatic.com": "fmc",
        "riseaquaticclub.com": "rise",
    }
    raw = os.getenv("SWIMRESULTS_COACH_EMAIL_DOMAINS", "").strip()
    if raw:
        parsed: dict[str, str] = {}
        for item in raw.split(","):
            entry = item.strip()
            if not entry or ":" not in entry:
                continue
            domain_raw, slug_raw = entry.split(":", 1)
            domain = domain_raw.strip().lower()
            slug = _normalize_tenant_slug(slug_raw)
            if domain and slug and registry.lookup(slug):
                parsed[domain] = slug
        if parsed:
            return parsed

    mapping = coach_email_domain_map(registry)
    if mapping:
        return mapping
    for domain, slug in default_mapping.items():
        if registry.lookup(slug):
            mapping[domain] = slug
    return mapping


def _configured_email_domain_map() -> dict[str, str]:
    raw = os.getenv("SWIMRESULTS_COACH_EMAIL_DOMAINS", "").strip()
    parsed: dict[str, str] = {}
    for item in raw.split(","):
        entry = item.strip()
        if not entry or ":" not in entry:
            continue
        domain_raw, slug_raw = entry.split(":", 1)
        domain = domain_raw.strip().lower().lstrip("@")
        slug = _normalize_tenant_slug(slug_raw)
        if domain and slug:
            parsed[domain] = slug
    return parsed




def parent_group_swimmer_names(
    connection: sqlite3.Connection,
    *,
    season_id: int,
    gender: str,
    age_group: str,
) -> list[str]:
    age_min, age_max = age_group_bounds(age_group)
    params: list[Any] = [season_id, gender]
    query = """
        SELECT DISTINCT s.name
        FROM swimmers s
        JOIN results r ON r.swimmer_id = s.swimmer_id
        WHERE r.season_id = ?
          AND s.gender = ?
          AND s.last_error IS NULL
          AND s.swimmer_age IS NOT NULL
    """
    if age_min is not None and age_max is not None:
        query += " AND s.swimmer_age BETWEEN ? AND ?"
        params.extend([age_min, age_max])
    elif age_min is not None:
        query += " AND s.swimmer_age >= ?"
        params.append(age_min)
    elif age_max is not None:
        query += " AND s.swimmer_age <= ?"
        params.append(age_max)

    query += " ORDER BY s.name"
    rows = connection.execute(query, tuple(params)).fetchall()
    return [str(row["name"]) for row in rows if row["name"]]


_CSP_DIRECTIVES = (
    "default-src 'self'; "
    # Alpine.js is loaded from jsdelivr; inline styles/handlers exist in templates.
    # Alpine.js (loaded from jsdelivr) uses `new Function()` to evaluate
    # template expressions like x-show / x-text / :class. CSP needs
    # 'unsafe-eval' or every Alpine expression silently fails — empty
    # callouts stay visible, x-show never hides elements, etc.
    "script-src 'self' 'unsafe-eval' https://cdn.jsdelivr.net; "
    "style-src 'self' https://fonts.googleapis.com 'unsafe-inline'; "
    "font-src 'self' https://fonts.gstatic.com data:; "
    "img-src 'self' data:; "
    "connect-src 'self'; "
    "frame-ancestors 'none'; "
    "base-uri 'self'; "
    "form-action 'self'; "
    "object-src 'none'"
)
_PERMISSIONS_POLICY = (
    "accelerometer=(), autoplay=(), camera=(), display-capture=(), "
    "encrypted-media=(), fullscreen=(self), geolocation=(), gyroscope=(), "
    "magnetometer=(), microphone=(), midi=(), payment=(), "
    "picture-in-picture=(), publickey-credentials-get=(), screen-wake-lock=(), "
    "sync-xhr=(self), usb=(), xr-spatial-tracking=()"
)


def _register_security_headers(app: Flask) -> None:
    @app.after_request
    def _apply_security_headers(response: Any) -> Any:
        # Defense-in-depth: edge (Caddy) may also set these. App-level headers
        # ensure they're present regardless of edge config drift.
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("Content-Security-Policy", _CSP_DIRECTIVES)
        response.headers.setdefault("Permissions-Policy", _PERMISSIONS_POLICY)
        # HSTS only when the cookie is also Secure — i.e. we believe we're
        # behind HTTPS. Avoid sending HSTS over a misconfigured plain-HTTP
        # local run, which would lock browsers out.
        if app.config.get("SESSION_COOKIE_SECURE"):
            response.headers.setdefault(
                "Strict-Transport-Security",
                "max-age=31536000; includeSubDomains",
            )
        return response


def _register_error_handlers(app: Flask) -> None:
    @app.errorhandler(413)
    def request_too_large(_error: Any) -> Any:
        path = request.path or ""
        max_upload_mb = int(app.config.get("MAX_CONTENT_LENGTH", 0)) // (1024 * 1024)
        if path.startswith("/api/") or "/api/" in path:
            from flask import jsonify

            return jsonify({"error": "Upload is too large", "max_upload_mb": max_upload_mb}), 413
        return_endpoint = "club_manage" if "/manage/" in path else "hy3_upload"
        return render_template(
            "413.html",
            max_upload_mb=max_upload_mb,
            return_endpoint=return_endpoint,
        ), 413

    @app.errorhandler(404)
    def page_not_found(_error: Any) -> tuple[str, int]:
        # JSON 404s for API callers; HTML for everyone else.
        path = request.path or ""
        if path.startswith("/api/") or "/api/" in path:
            from flask import jsonify

            return jsonify({"error": "Not found", "path": path}), 404
        return render_template("404.html", requested_path=path), 404

    @app.errorhandler(Exception)
    def unhandled_exception(error: Exception) -> Any:
        if isinstance(error, HTTPException):
            return error
        app.logger.exception("unhandled request exception request_id=%s", getattr(g, "request_id", ""))
        record_audit_event(
            "application.crash",
            "Unhandled application exception.",
            category="crash",
            level="error",
            status_code=500,
            exception=error,
        )
        path = request.path or ""
        if path.startswith("/api/") or "/api/" in path:
            from flask import jsonify

            return jsonify({"error": "Internal server error", "request_id": getattr(g, "request_id", "")}), 500
        return render_template("500.html", request_id=getattr(g, "request_id", "")), 500


def _register_request_logging(app: Flask) -> None:
    @app.before_request
    def _start_request_timer() -> None:
        g.request_started_at = time.perf_counter()
        g.request_id = uuid.uuid4().hex

    @app.after_request
    def _log_request(response: Any) -> Any:
        started_at = getattr(g, "request_started_at", None)
        if started_at is None:
            return response
        duration_ms = (time.perf_counter() - started_at) * 1000
        app.logger.info(
            "request id=%s method=%s path=%s status=%s duration_ms=%.2f",
            getattr(g, "request_id", ""),
            request.method,
            safe_request_path(),
            response.status_code,
            duration_ms,
        )
        response.headers.setdefault("X-Request-ID", getattr(g, "request_id", ""))
        return response


def register_app_routes(app: Flask, *, limiter: Any | None = None) -> None:
    register_auth_routes(
        app,
        age_groups=AGE_GROUPS,
        parent_share_scope_results_page=PARENT_SHARE_SCOPE_RESULTS_PAGE,
        parent_share_scope_spreadsheet=PARENT_SHARE_SCOPE_SPREADSHEET,
        parent_share_scope_spreadsheet_group=PARENT_SHARE_SCOPE_SPREADSHEET_GROUP,
        share_link_default_hours=SHARE_LINK_DEFAULT_HOURS,
        share_link_default_label=SHARE_LINK_DEFAULT_LABEL,
        fetch_share_link_by_id_fn=fetch_share_link_by_id,
        fetch_share_link_by_token_hash_fn=fetch_share_link_by_token_hash,
        is_share_link_active_fn=is_share_link_active,
        can_activate_share_link_fn=can_activate_share_link,
        build_parent_permissions_fn=build_parent_permissions,
        verify_coach_password_hash_fn=verify_coach_password_hash,
        verify_admin_credentials_fn=verify_admin_credentials,
        fetch_coach_account_by_email_fn=fetch_coach_account_by_email,
        fetch_coach_account_by_id_fn=fetch_coach_account_by_id,
        list_coach_accounts_fn=list_coach_accounts,
        list_coach_accounts_by_club_fn=list_coach_accounts_by_club,
        set_coach_account_active_fn=set_coach_account_active,
        set_coach_account_role_fn=set_coach_account_role,
        set_coach_account_scope_fn=set_coach_account_scope,
        delete_coach_account_fn=delete_coach_account,
        upsert_owner_account_fn=upsert_owner_account,
        admin_login_file_emails_fn=admin_login_file_emails,
        admin_login_password_hash_fn=admin_login_password_hash,
        create_coach_account_fn=create_coach_account,
        create_email_verification_token_fn=create_email_verification_token,
        consume_email_verification_token_fn=consume_email_verification_token,
        mark_coach_email_verified_fn=mark_coach_email_verified,
        create_password_reset_token_fn=create_password_reset_token,
        fetch_password_reset_token_fn=fetch_password_reset_token,
        reset_password_with_token_fn=reset_password_with_token,
        send_verification_email_fn=send_verification_email,
        send_password_reset_email_fn=send_password_reset_email,
        coach_email_domain_map=dict(app.config.get("COACH_EMAIL_DOMAIN_MAP") or {}),
        is_safe_next_path_fn=is_safe_next_path,
        hash_share_token_fn=hash_share_token,
        share_link_landing_path_fn=share_link_landing_path,
        normalize_parent_share_scope_fn=normalize_parent_share_scope,
        parent_share_scope_label_fn=parent_share_scope_label,
        is_expired_fn=is_expired,
        available_seasons_fn=available_seasons,
        parent_group_swimmer_names_fn=parent_group_swimmer_names,
        increment_share_link_usage_fn=increment_share_link_usage,
        create_share_link_fn=create_share_link,
        list_share_links_fn=list_share_links,
        revoke_share_link_fn=revoke_share_link,
        limiter=limiter,
        login_rate_limit=str(app.config.get("LOGIN_RATE_LIMIT", "10/minute")),
        signup_rate_limit=str(app.config.get("SIGNUP_RATE_LIMIT", "5/hour")),
        email_verification_rate_limit=str(app.config.get("EMAIL_VERIFICATION_RATE_LIMIT", "30/hour")),
        password_reset_rate_limit=str(app.config.get("PASSWORD_RESET_RATE_LIMIT", "5/hour")),
        password_reset_token_rate_limit=str(app.config.get("PASSWORD_RESET_TOKEN_RATE_LIMIT", "20/hour")),
        share_access_rate_limit=str(app.config.get("SHARE_ACCESS_RATE_LIMIT", "20/minute")),
        csrf_enabled=bool(app.config.get("CSRF_ENABLED", True)),
    )

    register_dashboard_routes(
        app,
        build_dashboard_summary_fn=build_dashboard_summary,
        fetch_dashboard_snapshot_fn=fetch_dashboard_snapshot,
    )

    register_swimmer_routes(
        app,
        fetch_swimmer_summaries_fn=fetch_swimmer_summaries,
        fetch_swimmer_detail_fn=fetch_swimmer_detail,
        roster_swimmers_fn=roster_swimmers,
        create_manual_swimmer_fn=create_manual_swimmer,
        update_roster_swimmer_fn=update_roster_swimmer,
        import_roster_profiles_fn=import_roster_profiles,
        csrf_enabled=bool(app.config.get("CSRF_ENABLED", True)),
    )

    register_analysis_routes(
        app,
        build_swimmer_analysis_fn=build_swimmer_analysis,
    )

    register_spreadsheet_routes(
        app,
        age_groups=AGE_GROUPS,
        parent_share_scope_spreadsheet_group=PARENT_SHARE_SCOPE_SPREADSHEET_GROUP,
        season_label_fn=season_label,
        available_seasons_fn=available_seasons,
        build_spreadsheet_payload_fn=build_spreadsheet_payload,
        list_planned_meets_fn=list_planned_meets,
        build_meet_entry_sheet_fn=build_meet_entry_sheet,
        save_meet_events_fn=save_meet_events,
        save_meet_entries_fn=save_meet_entries,
        csrf_enabled=bool(app.config.get("CSRF_ENABLED", True)),
    )

    register_standards_routes(
        app,
        national_standards_payload_fn=national_standards_payload,
    )

    register_hy3_routes(
        app,
        hy3_upload_dir=Path(app.config["HY3_UPLOAD_DIR"]),
        fetch_import_rows_fn=fetch_import_rows,
        fetch_member_summaries_fn=fetch_member_summaries,
        fetch_member_records_fn=fetch_member_records,
        hy3_display_name_fn=hy3_display_name,
        hy3_summary_counts_fn=hy3_summary_counts,
        save_uploaded_hy3_files_fn=save_uploaded_hy3_files,
        import_hy3_paths_fn=import_hy3_paths,
        max_hy3_files=int(app.config["MAX_HY3_FILES"]),
        hy3_stored_file_limit=int(app.config["HY3_STORED_FILE_LIMIT"]),
        hy3_storage_limit_bytes=int(app.config["HY3_STORAGE_LIMIT_BYTES"]),
        limiter=limiter,
        upload_rate_limit=str(app.config.get("HY3_UPLOAD_RATE_LIMIT", "30/hour")),
        api_import_rate_limit=str(app.config.get("HY3_API_IMPORT_RATE_LIMIT", "60/hour")),
        csrf_enabled=bool(app.config.get("CSRF_ENABLED", True)),
    )

    register_meet_routes(
        app,
        list_planned_meets_fn=list_planned_meets,
        fetch_planned_meet_fn=fetch_planned_meet,
        create_planned_meet_fn=create_planned_meet,
        update_planned_meet_fn=update_planned_meet,
        delete_planned_meet_fn=delete_planned_meet,
        list_meet_attendance_fn=list_meet_attendance,
        replace_attendance_statuses_fn=replace_attendance_statuses,
        csrf_enabled=bool(app.config.get("CSRF_ENABLED", True)),
    )

    register_relays_routes(
        app,
        build_relay_payload_fn=build_relay_payload,
    )

    register_export_routes(
        app,
        available_seasons_fn=available_seasons,
        csrf_enabled=bool(app.config.get("CSRF_ENABLED", True)),
    )

    register_adminpanel_routes(
        app,
        csrf_enabled=bool(app.config.get("CSRF_ENABLED", True)),
    )

    @app.get("/robots.txt")
    def robots_txt() -> Response:
        robots_path = PROJECT_ROOT / "robots.txt"
        text = robots_path.read_text(encoding="utf-8") if robots_path.exists() else "User-agent: *\nDisallow: /\n"
        return Response(text, mimetype="text/plain")

    register_health_routes(app)


def create_app(
    db_path: Path = DEFAULT_DB_PATH,
    hy3_db_path: Path = DEFAULT_HY3_DB_PATH,
    standards_db_path: Path = DEFAULT_STANDARDS_DB_PATH,
) -> Flask:
    load_env_file()
    app = Flask(
        __name__,
        template_folder=str(PROJECT_ROOT / "templates"),
        static_folder=str(PROJECT_ROOT / "static"),
    )
    app.wsgi_app = ClubPathPrefixMiddleware(app.wsgi_app)
    app.config["HY3_UPLOAD_DIR"] = str(
        Path(os.getenv("SWIMRESULTS_HY3_UPLOAD_DIR") or db_path.parent / "hy3_uploads")
    )
    raw_single_db_mode = os.getenv("SWIMRESULTS_SINGLE_DB")
    if raw_single_db_mode is None:
        single_db_mode = hy3_db_path == db_path
    else:
        single_db_mode = raw_single_db_mode.strip().lower() not in {"0", "false", "no"}
    if single_db_mode:
        hy3_db_path = db_path

    configure_runtime_app(
        app,
        db_path=db_path,
        hy3_db_path=hy3_db_path,
        standards_db_path=standards_db_path,
        set_active_standards_db_path_fn=set_active_standards_db_path,
        ensure_standards_db_fn=ensure_standards_db,
        migrate_hy3_tables_fn=lambda *, results_db_path, hy3_db_path: migrate_hy3_tables(
            results_db_path=results_db_path,
            hy3_db_path=hy3_db_path,
            connect_hy3_db_fn=connect_hy3_db,
        ),
    )
    bootstrap_registry = _build_tenant_registry(
        db_path=db_path,
        hy3_db_path=hy3_db_path,
        standards_db_path=standards_db_path,
    )
    bootstrap_domains = _build_coach_email_domain_map(bootstrap_registry)
    control_connection = connect_results_db(db_path)
    try:
        seed_clubs(
            control_connection,
            [
                {
                    "slug": tenant.slug,
                    "namespace_slug": tenant.database_slug,
                    "display_name": tenant.display_name,
                    "team_codes": ",".join(sorted(tenant.team_codes)),
                    "coach_email_domains": ",".join(
                        sorted(domain for domain, slug in bootstrap_domains.items() if slug == tenant.slug)
                    ),
                    "is_default": tenant.slug == bootstrap_registry.default.slug,
                }
                for tenant in bootstrap_registry.all()
            ],
            created_at=datetime.now(UTC).isoformat(),
        )
        persistent_clubs = list_persisted_clubs(control_connection)
    finally:
        control_connection.close()
    app.config["TENANT_REGISTRY"] = tenant_registry_from_rows(
        persistent_clubs,
        results_db_path=db_path,
        hy3_db_path=hy3_db_path,
        standards_db_path=standards_db_path,
    )
    app.config["COACH_EMAIL_DOMAIN_MAP"] = coach_email_domain_map(app.config["TENANT_REGISTRY"])
    app.config["CONNECT_RESULTS_DB"] = connect_results_db
    app.config["CONNECT_HY3_DB"] = connect_hy3_db
    app.config["APP_STARTED_AT"] = datetime.now(UTC)
    app.config.setdefault("CSRF_ENABLED", True)
    app.config.setdefault("LOGIN_RATE_LIMIT", "10/minute")
    app.config.setdefault("SIGNUP_RATE_LIMIT", "5/hour")
    app.config.setdefault("EMAIL_VERIFICATION_RATE_LIMIT", "30/hour")
    app.config.setdefault("PASSWORD_RESET_RATE_LIMIT", "5/hour")
    app.config.setdefault("PASSWORD_RESET_TOKEN_RATE_LIMIT", "20/hour")
    app.config.setdefault("SHARE_ACCESS_RATE_LIMIT", "20/minute")
    app.config.setdefault("HY3_UPLOAD_RATE_LIMIT", "30/hour")
    app.config.setdefault("HY3_API_IMPORT_RATE_LIMIT", "60/hour")
    configure_audit_defaults(app)

    if not app.logger.handlers:
        logging.basicConfig(level=logging.INFO)

    _register_request_logging(app)
    _register_security_headers(app)
    _register_error_handlers(app)
    register_db_teardown(app)

    limiter: Any | None = None
    if Limiter is not None:
        limiter = Limiter(
            key_func=request_client_ip,
            app=app,
            default_limits=[],
            storage_uri="memory://",
        )

    register_app_routes(app, limiter=limiter)
    return app


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Serve a local FMC results web app.")
    parser.add_argument("--db", default=str(DEFAULT_DB_PATH))
    parser.add_argument("--hy3-db", default=str(DEFAULT_HY3_DB_PATH))
    parser.add_argument("--standards-db", default=str(DEFAULT_STANDARDS_DB_PATH))
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=80)
    parser.add_argument("--debug", action="store_true")
    parser.add_argument(
        "--threads",
        type=int,
        default=int(os.getenv("SWIMRESULTS_THREADS", "8")),
        help="Waitress worker thread count (production mode only).",
    )
    return parser


def _send_sd_notify(message: str) -> None:
    address = os.environ.get("NOTIFY_SOCKET")
    if not address:
        return
    if address.startswith("@"):
        address = "\0" + address[1:]
    try:
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        try:
            sock.connect(address)
            sock.sendall(message.encode("utf-8"))
        finally:
            sock.close()
    except OSError:
        pass


def _start_watchdog_heartbeat(host: str, port: int, logger: logging.Logger) -> None:
    raw = os.environ.get("WATCHDOG_USEC")
    if not raw:
        return
    try:
        interval = max(int(raw) // 2_000_000, 1)
    except ValueError:
        return

    probe_host = "127.0.0.1" if host in {"0.0.0.0", ""} else host
    health_url = f"http://{probe_host}:{port}/health"

    def pulse() -> None:
        time.sleep(1)
        consecutive_failures = 0
        while True:
            try:
                with urlopen(health_url, timeout=interval) as response:
                    if 200 <= response.status < 500:
                        _send_sd_notify("WATCHDOG=1")
                        consecutive_failures = 0
                    else:
                        consecutive_failures += 1
                        logger.warning("watchdog health check returned %s", response.status)
            except (URLError, OSError) as exc:
                consecutive_failures += 1
                if consecutive_failures >= 2:
                    logger.warning("watchdog health check failed: %s", exc)
            time.sleep(interval)

    threading.Thread(target=pulse, name="systemd-watchdog", daemon=True).start()


def _waitress_server_options(app: Flask, *, host: str, port: int, threads: int) -> dict[str, Any]:
    options: dict[str, Any] = {
        "host": host,
        "port": port,
        "threads": threads,
        "ident": "swimresults",
        "max_request_body_size": int(app.config["MAX_CONTENT_LENGTH"]),
        "max_request_header_size": 64 * 1024,
    }
    if trust_proxy_headers_enabled(app.config):
        if host not in {"127.0.0.1", "::1"}:
            raise ValueError("Trusted proxy headers require a loopback Waitress bind address.")
        options.update(
            trusted_proxy=host,
            trusted_proxy_count=1,
            trusted_proxy_headers="x-forwarded-for x-forwarded-host x-forwarded-proto",
            clear_untrusted_proxy_headers=True,
        )
    return options


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    # Coach login is now strictly DB-backed and admin login reads `mylogin.txt`,
    # so there's no env credential to enforce here. The secret-key + cookie
    # secure checks fire inside `configure_runtime_app`.
    app = create_app(Path(args.db), Path(args.hy3_db), Path(args.standards_db))
    if args.debug:
        app.run(host=args.host, port=args.port, debug=True)
        return 0

    from waitress.server import create_server

    try:
        server = create_server(
            app,
            **_waitress_server_options(
                app,
                host=args.host,
                port=args.port,
                threads=args.threads,
            ),
        )
    except OSError as exc:
        app.logger.error("waitress failed to bind %s:%s — %s", args.host, args.port, exc)
        return 1

    app.logger.info(
        "serving via waitress host=%s port=%s threads=%s", args.host, args.port, args.threads
    )
    _send_sd_notify("READY=1")
    _start_watchdog_heartbeat(args.host, args.port, app.logger)
    try:
        server.run()
    except KeyboardInterrupt:
        app.logger.info("waitress received KeyboardInterrupt, stopping")
    except Exception:
        app.logger.exception("waitress crashed while serving")
        return 1
    return 0
