from __future__ import annotations

import logging
import os
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from flask import Flask, Response, g, jsonify, render_template, request
from werkzeug.exceptions import HTTPException

try:
    from flask_limiter import Limiter
except (
    ImportError
):  # pragma: no cover - dependency is expected in deployed environments
    Limiter = None

from swimresults.api.dispatcher import register_query_routes
from swimresults.admin.web import register_adminpanel_routes
from swimresults.admin.members_web import register_management_routes
from swimresults.access.web import register_auth_routes
from swimresults.admin.audit.service import configure_audit_defaults, record_audit_event
from swimresults.clubs.repository import list_clubs as list_persisted_clubs, seed_clubs
from swimresults.clubs.service import coach_email_domain_map, tenant_registry_from_rows
from swimresults.clubs.dashboard.web import register_dashboard_routes
from swimresults.access.web import register_entry_routes
from swimresults.athletes.transfers.web import register_athlete_routes
from swimresults.imports.web import register_import_routes
from swimresults.meets.web import register_meet_routes
from swimresults.platform.bootstrap import configure_runtime_app, load_env_file
from swimresults.platform.club_routing import TenantRoutes, register_tenant_routing
from swimresults.platform.database import connect_results_db
from swimresults.platform.health import register_health_routes
from swimresults.platform.request_db import register_db_teardown
from swimresults.platform.request_limits import RequestLimits
from swimresults.platform.public_demo import register_demo_routes
from swimresults.platform.release import build_id
from swimresults.platform.upload_throttle import UploadThrottleMiddleware
from swimresults.shared.web_security import HSTS_POLICY, request_client_ip, safe_request_path
from swimresults.shared.standard_tables import AchievementAppearance
from swimresults.results.standards.loader import (
    ensure_standards_db,
    set_active_standards_db_path,
)
from swimresults.results.standards.web import register_standard_routes
from swimresults.results.relays.web import register_relays_routes
from swimresults.athletes.rosters.web import register_seasonal_roster_routes
from swimresults.results.groups.web import register_spreadsheet_routes
from swimresults.results.personal_bests.web import register_personal_best_routes
from swimresults.athletes.profiles.web import register_swimmer_routes
from swimresults.athletes.web import register_athlete_results_routes
from swimresults.meets.entries_web import register_meet_entry_routes
from swimresults.platform.tenants import Tenant, TenantRegistry
from swimresults.shared.paths import (
    PROJECT_ROOT,
    STATIC_DIR,
    TEMPLATES_DIR,
    DEFAULT_STANDARDS_DB_PATH,
)


DEFAULT_DB_PATH = Path("results/swimresults.sqlite")


def _normalize_tenant_slug(value: str) -> str:
    cleaned = "".join(
        ch if (ch.isalnum() or ch in {"_", "-"}) else "_"
        for ch in value.strip().lower()
    )
    cleaned = cleaned.replace("-", "_").strip("_")
    return cleaned or "default"


def _build_tenant_registry(
    *,
    db_path: Path,
    standards_db_path: Path,
) -> TenantRegistry:
    def team_codes_for_slug(slug: str) -> frozenset[str]:
        normalized = _normalize_tenant_slug(slug)
        defaults: dict[str, frozenset[str]] = {
            "fmc": frozenset({"FMC", "ILFMC"}),
            "rise": frozenset({"RISE", "RAC", "ILRAC"}),
        }
        return defaults.get(normalized, frozenset({normalized.upper()}))

    default_slug = _normalize_tenant_slug(
        os.getenv("SWIMRESULTS_DEFAULT_TENANT", "fmc")
    )
    default_label = os.getenv("SWIMRESULTS_DEFAULT_TENANT_LABEL", "FMC Swim")

    default_tenant = Tenant(
        slug=default_slug,
        display_name=default_label,
        results_db_path=db_path,
        standards_db_path=standards_db_path,
        team_codes=team_codes_for_slug(default_slug),
        namespace_slug=default_slug,
        coach_email_domains=frozenset({"fmcaquatic.com"})
        if default_slug == "fmc"
        else frozenset(),
    )

    raw = os.getenv("SWIMRESULTS_CLUBS", "").strip()
    if not raw:
        fallback_rise = Tenant(
            slug="rise",
            display_name="Rise Aquatic Club",
            results_db_path=db_path,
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
            standards_db_path=standards_db_path,
            team_codes=team_codes_for_slug(slug),
            namespace_slug=slug,
            coach_email_domains=frozenset(
                domain
                for domain, mapped_slug in _configured_email_domain_map().items()
                if mapped_slug == slug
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


_CSP_DIRECTIVES = (
    "default-src 'self'; "
    # The pinned local Alpine build evaluates template expressions with new Function.
    "script-src 'self' 'unsafe-eval'; "
    "style-src 'self' 'unsafe-inline'; "
    "font-src 'self' data:; "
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
        response.headers["X-Swimresults-Build"] = app.config["APP_BUILD_ID"]
        # HSTS only when the cookie is also Secure — i.e. we believe we're
        # behind HTTPS. Avoid sending HSTS over a misconfigured plain-HTTP
        # local run, which would lock browsers out.
        if app.config.get("SESSION_COOKIE_SECURE"):
            response.headers.setdefault(
                "Strict-Transport-Security",
                HSTS_POLICY,
            )
        return response


def _register_error_handlers(app: Flask) -> None:
    @app.errorhandler(413)
    def request_too_large(_error: Any) -> Any:
        path = request.path or ""
        max_upload_mb = int(
            app.config.get("MAX_UPLOAD_BYTES", app.config.get("MAX_CONTENT_LENGTH", 0))
        ) // (1024 * 1024)
        if request.environ.get("swimresults.club_slug") and "/api/" in path:
            from flask import jsonify

            return jsonify(
                {
                    "error": f"Upload cannot be imported because it exceeds the {max_upload_mb} MB limit.",
                    "max_upload_mb": max_upload_mb,
                }
            ), 413
        return_endpoint = "club_manage" if "/manage/" in path else "import_upload"
        return render_template(
            "413.html",
            max_upload_mb=max_upload_mb,
            return_endpoint=return_endpoint,
        ), 413

    @app.errorhandler(404)
    def page_not_found(_error: Any) -> tuple[str, int]:
        path = request.path or ""
        if not request.environ.get("swimresults.club_slug"):
            path_parts = path.split("/", 3)
            registry = app.config.get("TENANT_REGISTRY")
            path_slug = (
                path_parts[2] if len(path_parts) > 2 and path_parts[1] == "club" else ""
            )
            if registry is not None and registry.lookup(path_slug) is not None:
                request.environ["swimresults.club_slug"] = path_slug
        if not request.environ.get("swimresults.club_slug"):
            return render_template(
                "404.html",
                requested_path=path,
                show_nav=False,
                is_coach=False,
                is_parent=False,
            ), 404
        if request.environ.get("swimresults.club_slug") and "/api/" in path:
            from flask import jsonify

            return jsonify({"error": "Not found", "path": path}), 404
        return render_template("404.html", requested_path=path), 404

    @app.errorhandler(Exception)
    def unhandled_exception(error: Exception) -> Any:
        if isinstance(error, HTTPException):
            return error
        app.logger.exception(
            "unhandled request exception request_id=%s", getattr(g, "request_id", "")
        )
        record_audit_event(
            "application.crash",
            "Unhandled application exception.",
            category="crash",
            level="error",
            status_code=500,
            exception=error,
        )
        path = request.path or ""
        if request.environ.get("swimresults.club_slug") and "/api/" in path:
            from flask import jsonify

            return jsonify(
                {
                    "error": "Internal server error",
                    "request_id": getattr(g, "request_id", ""),
                }
            ), 500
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
        request_id = g.request_id
        scanner = g.get("scanner_category")
        route = "<unmatched>"
        if request.url_rule:
            route = "<scanner>" if scanner else safe_request_path()
        app.logger.info(
            "request id=%s method=%s path=%s status=%s duration_ms=%.2f%s",
            request_id,
            request.method,
            route,
            response.status_code,
            duration_ms,
            f" scanner={scanner}" if scanner else "",
        )
        if (response.status_code == 429 or scanner) and not g.get("rate_limit_already_reported"):
            if scanner == "environment":
                action, description = "security.env_probe", "Request targeted an environment file."
            elif scanner:
                action, description = "security.scanner_probe", "Request matched a scanner path."
            else:
                action, description = "security.rate_limited", "Request exceeded a rate limit."
            app.logger.warning("%s ip=%s request_id=%s status=%s", action, request_client_ip(), request_id, response.status_code)
            record_audit_event(
                action, description,
                category="request_security", level="warning", status_code=response.status_code,
                metadata={"probe_category": scanner} if scanner else None,
            )
        response.headers.setdefault("X-Request-ID", request_id)
        return response


def register_app_routes(
    app: Flask, *, limiter: Any | None = None, request_limits: RequestLimits | None = None,
) -> None:
    register_demo_routes(app)
    tenant_routes = TenantRoutes(app)
    auth_routes = TenantRoutes(app, global_paths=("/admin",), dual_paths=("/logout",))
    dashboard_routes = TenantRoutes(app, dual_paths=("/",))

    register_auth_routes(auth_routes, limiter=limiter, request_limits=request_limits)
    register_management_routes(auth_routes)
    from swimresults.clubs.branding.web import register_branding_routes
    from swimresults.access.invitations.web import register_invitation_routes
    from swimresults.clubs.settings_web import register_club_settings_routes
    from swimresults.access.profile.web import register_profile_routes
    register_club_settings_routes(tenant_routes)
    register_profile_routes(tenant_routes, limiter=limiter)
    register_branding_routes(tenant_routes)
    register_invitation_routes(tenant_routes, limiter=limiter)
    register_standard_routes(
        tenant_routes, csrf_enabled=bool(app.config.get("CSRF_ENABLED", True))
    )
    register_entry_routes(app, limiter=limiter)
    register_dashboard_routes(dashboard_routes)

    register_athlete_results_routes(tenant_routes)
    register_swimmer_routes(
        tenant_routes, csrf_enabled=bool(app.config.get("CSRF_ENABLED", True))
    )
    register_seasonal_roster_routes(
        tenant_routes, csrf_enabled=bool(app.config.get("CSRF_ENABLED", True))
    )

    register_query_routes(tenant_routes)

    register_spreadsheet_routes(
        tenant_routes, csrf_enabled=bool(app.config.get("CSRF_ENABLED", True))
    )
    register_personal_best_routes(
        tenant_routes, csrf_enabled=bool(app.config.get("CSRF_ENABLED", True))
    )
    register_meet_entry_routes(
        tenant_routes, csrf_enabled=bool(app.config.get("CSRF_ENABLED", True))
    )

    register_import_routes(
        tenant_routes,
        import_upload_dir=Path(app.config["HY3_UPLOAD_DIR"]),
        max_hy3_files=int(app.config["MAX_HY3_FILES"]),
        max_upload_bytes=int(app.config["MAX_UPLOAD_BYTES"]),
        upload_bytes_per_second=int(app.config["UPLOAD_RATE_BYTES_PER_SECOND"]),
    )

    from swimresults.imports.api import register_submission_api

    register_submission_api(
        tenant_routes,
        upload_dir=Path(app.config["HY3_UPLOAD_DIR"]),
        max_files=int(app.config["MAX_HY3_FILES"]),
        max_bytes=int(app.config["MAX_UPLOAD_BYTES"]),
        stored_file_limit=int(app.config["HY3_STORED_FILE_LIMIT"]),
        storage_bytes=int(app.config["HY3_STORAGE_LIMIT_BYTES"]),
        csrf_enabled=bool(app.config.get("CSRF_ENABLED", True)),
        limiter=limiter,
        upload_rate_limit=app.config["HY3_UPLOAD_RATE_LIMIT"],
    )

    register_meet_routes(
        tenant_routes, csrf_enabled=bool(app.config.get("CSRF_ENABLED", True))
    )

    register_relays_routes(tenant_routes)

    register_athlete_routes(app)
    register_adminpanel_routes(
        app,
        csrf_enabled=bool(app.config.get("CSRF_ENABLED", True)),
    )

    @app.get("/robots.txt")
    def robots_txt() -> Response:
        robots_path = PROJECT_ROOT / "robots.txt"
        text = (
            robots_path.read_text(encoding="utf-8")
            if robots_path.exists()
            else "User-agent: *\nDisallow: /\n"
        )
        return Response(text, mimetype="text/plain")

    register_health_routes(app)


def create_app(
    db_path: Path = DEFAULT_DB_PATH,
    standards_db_path: Path = DEFAULT_STANDARDS_DB_PATH,
) -> Flask:
    load_env_file()
    app = Flask(
        __name__,
        template_folder=str(TEMPLATES_DIR),
        static_folder=str(STATIC_DIR),
    )
    app.config["APP_BUILD_ID"] = build_id()
    app.config["DEMO_DIR"] = os.getenv("SWIMRESULTS_DEMO_DIR", "").strip()
    from swimresults.platform.browser_session import BrowserSessionInterface

    app.session_interface = BrowserSessionInterface()

    def reject_outdated_browser_mutation():
        if request.method in {"GET", "HEAD", "OPTIONS"}:
            return None
        if request.headers.get("Sec-Fetch-Site") != "same-origin":
            return None
        if request.headers.get("Sec-Fetch-Mode") == "navigate":
            return None
        if request.headers.get("X-Swimresults-Build") == app.config["APP_BUILD_ID"]:
            return None
        message = "The site was updated. Reload this page before saving changes."
        if "/api/v1/" in request.path:
            return jsonify(
                error={"code": "client_outdated", "message": message, "details": {}}
            ), 409
        return Response(message, status=409, mimetype="text/plain")

    from swimresults.platform.response_encoding import register_response_encoding

    register_response_encoding(app)
    from swimresults.shared.paths import original_upload_name

    app.jinja_env.filters["original_upload_name"] = original_upload_name
    app.jinja_env.globals["achievement_appearance"] = lambda label: (
        AchievementAppearance.for_label(label).as_dict()
    )
    register_tenant_routing(app)
    app.config["HY3_UPLOAD_DIR"] = str(
        Path(os.getenv("SWIMRESULTS_HY3_UPLOAD_DIR") or db_path.parent / "hy3_uploads")
    )
    configure_runtime_app(
        app,
        db_path=db_path,
        standards_db_path=standards_db_path,
        set_active_standards_db_path_fn=lambda _path: set_active_standards_db_path(
            db_path
        ),
        ensure_standards_db_fn=lambda _path: ensure_standards_db(db_path),
    )
    bootstrap_registry = _build_tenant_registry(
        db_path=db_path,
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
                        sorted(
                            domain
                            for domain, slug in bootstrap_domains.items()
                            if slug == tenant.slug
                        )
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
        standards_db_path=standards_db_path,
    )

    app.config["CONNECT_RESULTS_DB"] = connect_results_db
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
    app.wsgi_app = UploadThrottleMiddleware(
        app.wsgi_app,
        bytes_per_second=int(app.config["UPLOAD_RATE_BYTES_PER_SECOND"]),
    )

    app.logger.setLevel(logging.INFO)

    _register_request_logging(app)
    _register_security_headers(app)
    from swimresults.api.http import register_api_http

    register_api_http(app)
    _register_error_handlers(app)
    register_db_teardown(app)

    limiter: Any | None = None
    request_limits = None
    if Limiter is not None:
        limiter = Limiter(
            key_func=request_client_ip,
            default_limits=[],
            storage_uri="memory://",
        )
        request_limits = RequestLimits(limiter)
        app.before_request(request_limits.check_scanner)

    app.before_request(reject_outdated_browser_mutation)
    if limiter is not None:
        limiter.init_app(app)
    register_app_routes(app, limiter=limiter, request_limits=request_limits)
    return app
