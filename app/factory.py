from __future__ import annotations

import argparse
import logging
import os
import sqlite3
import time
from pathlib import Path
from typing import Any

from flask import Flask, g, request
from werkzeug.security import generate_password_hash

try:
    from flask_limiter import Limiter
    from flask_limiter.util import get_remote_address
except ImportError:  # pragma: no cover - dependency is expected in deployed environments
    Limiter = None
    get_remote_address = None

from auth.repository import (
    create_share_link,
    fetch_share_link_by_id,
    fetch_share_link_by_token_hash,
    increment_share_link_usage,
    init_auth_db,
    list_share_links,
    revoke_share_link,
)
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
    verify_coach_credentials,
)
from auth.web import register_auth_routes
from hy3.service import hy3_display_name, hy3_summary_counts, save_uploaded_hy3_files
from hy3.web import register_hy3_routes
from infra.bootstrap import configure_runtime_app
from infra.database import connect_hy3_db as infra_connect_hy3_db
from infra.database import connect_results_db as infra_connect_results_db
from infra.database import migrate_hy3_tables
from infra.health import register_health_routes
from intake.fmc import init_db as init_results_db
from intake.hy3tosqlite import (
    export_csv,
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
from shared.time_utils import season_label
from standards.loader import ensure_standards_db, set_active_standards_db_path
from standards.service import national_standards_payload
from standards.web import register_standards_routes
from spreadsheet.web import register_spreadsheet_routes
from swimmers.web import register_swimmer_routes

from .compat import available_seasons, build_spreadsheet_payload, fetch_swimmer_detail, fetch_swimmer_summaries


DEFAULT_DB_PATH = Path("results/fmc_swimcloud.sqlite")
DEFAULT_HY3_DB_PATH = Path("results/hy3_swimmers.sqlite")
DEFAULT_STANDARDS_DB_PATH = Path("standards/standards.sqlite")
HY3_UPLOAD_DIR = Path("results/hy3_uploads")
PROJECT_ROOT = Path(__file__).resolve().parents[1]

COACH_LOGIN_EMAIL = os.getenv("COACH_LOGIN_EMAIL", "example@example.com").strip().lower()
COACH_LOGIN_PASSWORD_HASH_FROM_ENV = os.getenv("COACH_LOGIN_PASSWORD_HASH", "").strip()
COACH_LOGIN_PASSWORD_HASH = COACH_LOGIN_PASSWORD_HASH_FROM_ENV or generate_password_hash("1234")


def connect_results_db(db_path: Path) -> sqlite3.Connection:
    return infra_connect_results_db(
        db_path,
        init_results_db_fn=init_results_db,
        init_auth_db_fn=init_auth_db,
    )


def connect_hy3_db(db_path: Path) -> sqlite3.Connection:
    return infra_connect_hy3_db(db_path, init_hy3_db_fn=init_hy3_db)


def _register_request_logging(app: Flask) -> None:
    @app.before_request
    def _start_request_timer() -> None:
        g.request_started_at = time.perf_counter()

    @app.after_request
    def _log_request(response: Any) -> Any:
        started_at = getattr(g, "request_started_at", None)
        if started_at is None:
            return response
        duration_ms = (time.perf_counter() - started_at) * 1000
        app.logger.info(
            "request method=%s path=%s status=%s duration_ms=%.2f",
            request.method,
            request.path,
            response.status_code,
            duration_ms,
        )
        return response


def register_app_routes(app: Flask, *, limiter: Any | None = None) -> None:
    register_auth_routes(
        app,
        coach_login_email=COACH_LOGIN_EMAIL,
        age_groups=AGE_GROUPS,
        parent_share_scope_results_page=PARENT_SHARE_SCOPE_RESULTS_PAGE,
        parent_share_scope_spreadsheet=PARENT_SHARE_SCOPE_SPREADSHEET,
        parent_share_scope_spreadsheet_group=PARENT_SHARE_SCOPE_SPREADSHEET_GROUP,
        share_link_default_hours=SHARE_LINK_DEFAULT_HOURS,
        share_link_default_label=SHARE_LINK_DEFAULT_LABEL,
        connect_results_db_fn=connect_results_db,
        fetch_share_link_by_id_fn=fetch_share_link_by_id,
        fetch_share_link_by_token_hash_fn=fetch_share_link_by_token_hash,
        is_share_link_active_fn=is_share_link_active,
        can_activate_share_link_fn=can_activate_share_link,
        build_parent_permissions_fn=build_parent_permissions,
        verify_coach_credentials_fn=lambda email, password: verify_coach_credentials(
            email,
            password,
            coach_login_email=COACH_LOGIN_EMAIL,
            coach_login_password_hash=COACH_LOGIN_PASSWORD_HASH,
        ),
        is_safe_next_path_fn=is_safe_next_path,
        hash_share_token_fn=hash_share_token,
        share_link_landing_path_fn=share_link_landing_path,
        normalize_parent_share_scope_fn=normalize_parent_share_scope,
        parent_share_scope_label_fn=parent_share_scope_label,
        is_expired_fn=is_expired,
        available_seasons_fn=available_seasons,
        increment_share_link_usage_fn=increment_share_link_usage,
        create_share_link_fn=create_share_link,
        list_share_links_fn=list_share_links,
        revoke_share_link_fn=revoke_share_link,
        limiter=limiter,
        login_rate_limit=str(app.config.get("LOGIN_RATE_LIMIT", "10/minute")),
        share_access_rate_limit=str(app.config.get("SHARE_ACCESS_RATE_LIMIT", "20/minute")),
        csrf_enabled=bool(app.config.get("CSRF_ENABLED", True)),
    )

    register_swimmer_routes(
        app,
        connect_results_db_fn=connect_results_db,
        fetch_swimmer_summaries_fn=fetch_swimmer_summaries,
        fetch_swimmer_detail_fn=fetch_swimmer_detail,
    )

    register_spreadsheet_routes(
        app,
        age_groups=AGE_GROUPS,
        parent_share_scope_spreadsheet_group=PARENT_SHARE_SCOPE_SPREADSHEET_GROUP,
        connect_results_db_fn=connect_results_db,
        season_label_fn=season_label,
        available_seasons_fn=available_seasons,
        build_spreadsheet_payload_fn=build_spreadsheet_payload,
    )

    register_standards_routes(
        app,
        national_standards_payload_fn=national_standards_payload,
    )

    register_hy3_routes(
        app,
        hy3_upload_dir=HY3_UPLOAD_DIR,
        connect_hy3_db_fn=connect_hy3_db,
        connect_results_db_fn=connect_results_db,
        fetch_import_rows_fn=fetch_import_rows,
        fetch_member_summaries_fn=fetch_member_summaries,
        fetch_member_records_fn=fetch_member_records,
        hy3_display_name_fn=hy3_display_name,
        hy3_summary_counts_fn=hy3_summary_counts,
        save_uploaded_hy3_files_fn=save_uploaded_hy3_files,
        import_hy3_paths_fn=import_hy3_paths,
        export_hy3_csv_fn=export_csv,
        csrf_enabled=bool(app.config.get("CSRF_ENABLED", True)),
    )

    register_health_routes(
        app,
        connect_results_db_fn=connect_results_db,
        connect_hy3_db_fn=connect_hy3_db,
    )


def create_app(
    db_path: Path = DEFAULT_DB_PATH,
    hy3_db_path: Path = DEFAULT_HY3_DB_PATH,
    standards_db_path: Path = DEFAULT_STANDARDS_DB_PATH,
) -> Flask:
    app = Flask(
        __name__,
        template_folder=str(PROJECT_ROOT / "templates"),
        static_folder=str(PROJECT_ROOT / "static"),
    )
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
    app.config.setdefault("CSRF_ENABLED", True)
    app.config.setdefault("LOGIN_RATE_LIMIT", "10/minute")
    app.config.setdefault("SHARE_ACCESS_RATE_LIMIT", "20/minute")

    if not app.logger.handlers:
        logging.basicConfig(level=logging.INFO)

    _register_request_logging(app)

    limiter: Any | None = None
    if Limiter is not None and get_remote_address is not None:
        limiter = Limiter(
            key_func=get_remote_address,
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
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    if (
        not args.debug
        and args.host not in {"127.0.0.1", "localhost", "::1"}
        and not COACH_LOGIN_PASSWORD_HASH_FROM_ENV
    ):
        raise SystemExit("COACH_LOGIN_PASSWORD_HASH must be set for non-local non-debug runs.")
    app = create_app(Path(args.db), Path(args.hy3_db), Path(args.standards_db))
    app.run(host=args.host, port=args.port, debug=args.debug)
    return 0
