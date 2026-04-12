from __future__ import annotations

import argparse
import os
import sqlite3
from pathlib import Path
from typing import Any

from flask import Flask

try:
    from flask_limiter import Limiter
    from flask_limiter.util import get_remote_address
except ImportError:  # pragma: no cover - dependency is expected in deployed environments
    Limiter = None
    get_remote_address = None

from auth.repository import (
    create_share_link as auth_create_share_link,
    fetch_share_link_by_id as auth_fetch_share_link_by_id,
    fetch_share_link_by_token_hash as auth_fetch_share_link_by_token_hash,
    increment_share_link_usage as auth_increment_share_link_usage,
    init_auth_db as auth_init_auth_db,
    list_share_links as auth_list_share_links,
    revoke_share_link as auth_revoke_share_link,
)
from auth.service import (
    build_parent_permissions as auth_build_parent_permissions,
    can_activate_share_link as auth_can_activate_share_link,
    hash_share_token as auth_hash_share_token,
    is_expired as auth_is_expired,
    is_safe_next_path as auth_is_safe_next_path,
    is_share_link_active as auth_is_share_link_active,
    normalize_parent_share_scope as auth_normalize_parent_share_scope,
    parent_share_scope_label as auth_parent_share_scope_label,
    share_link_landing_path as auth_share_link_landing_path,
    verify_coach_credentials as auth_verify_coach_credentials,
)
from auth.web import register_auth_routes
from intake.fmc import init_db as init_results_db
from intake.hy3tosqlite import export_csv as export_hy3_csv
from intake.hy3tosqlite import fetch_import_rows, fetch_member_records, fetch_member_summaries, import_hy3_paths, init_db as init_hy3_db
from infra.bootstrap import configure_runtime_app
from infra.database import (
    connect_hy3_db as infra_connect_hy3_db,
    connect_results_db as infra_connect_results_db,
    migrate_hy3_tables as infra_migrate_hy3_tables,
)
from shared.constants import (
    AGE_GROUPS,
    FMC_TEAM_MEET_MIN_SWIMMERS,
    PARENT_SHARE_SCOPE_RESULTS_PAGE,
    PARENT_SHARE_SCOPE_SPREADSHEET,
    PARENT_SHARE_SCOPE_SPREADSHEET_GROUP,
    SHARE_LINK_DEFAULT_HOURS,
    SHARE_LINK_DEFAULT_LABEL,
    SPREADSHEET_COURSE,
    SPREADSHEET_COURSE_CODE,
    STANDARD_LABEL_ORDER,
)
from shared.meet_filters import (
    include_manual_spreadsheet_meet as shared_include_manual_spreadsheet_meet,
    likely_fmc_team_meet as shared_likely_fmc_team_meet,
    manual_spreadsheet_meet_filters as shared_manual_spreadsheet_meet_filters,
    resolve_standard_rule as shared_resolve_standard_rule,
    standard_context_text as shared_standard_context_text,
)
from shared.time_utils import (
    age_group_for_age as shared_age_group_for_age,
    age_group_for_event_age as shared_age_group_for_event_age,
    compute_status as shared_compute_status,
    event_sort_key as shared_event_sort_key,
    illinois_age_label as shared_illinois_age_label,
    normalize_illinois_event_name as shared_normalize_illinois_event_name,
    normalize_match_text as shared_normalize_match_text,
    season_label as shared_season_label,
    standards_course as shared_standards_course,
    standards_event_name as shared_standards_event_name,
    standards_gender as shared_standards_gender,
)
from standards.loader import (
    ensure_standards_db as standards_ensure_standards_db,
    load_illinois_standards as standards_load_illinois_standards,
    load_national_standards as standards_load_national_standards,
    set_active_standards_db_path as standards_set_active_standards_db_path,
)
from standards.service import (
    classify_illinois_qualifiers as standards_classify_illinois_qualifiers,
    classify_standard as standards_classify_standard,
    national_standards_payload as standards_national_standards_payload,
    spreadsheet_cell_payload as standards_spreadsheet_cell_payload,
    spreadsheet_columns as standards_spreadsheet_columns,
    spreadsheet_cut_rows as standards_spreadsheet_cut_rows,
    spreadsheet_standard_rows as standards_spreadsheet_standard_rows,
)
from standards.web import register_standards_routes
from hy3.service import (
    hy3_display_name as hy3_service_display_name,
    hy3_summary_counts as hy3_service_summary_counts,
    save_uploaded_hy3_files as hy3_service_save_uploaded_hy3_files,
)
from hy3.web import register_hy3_routes
from spreadsheet.service import build_spreadsheet_payload as spreadsheet_build_spreadsheet_payload
from spreadsheet.web import register_spreadsheet_routes
from swimmers.service import (
    available_seasons as swimmers_available_seasons,
    fetch_swimmer_detail as swimmers_fetch_swimmer_detail,
    fetch_swimmer_summaries as swimmers_fetch_swimmer_summaries,
)
from swimmers.web import register_swimmer_routes


DEFAULT_DB_PATH = Path("results/fmc_swimcloud.sqlite")
DEFAULT_HY3_DB_PATH = Path("results/hy3_swimmers.sqlite")
DEFAULT_STANDARDS_DB_PATH = Path("standards/standards.sqlite")
HY3_UPLOAD_DIR = Path("results/hy3_uploads")

COACH_LOGIN_EMAIL = os.getenv("COACH_LOGIN_EMAIL", "example@example.com").strip().lower()
COACH_LOGIN_PASSWORD_HASH = os.getenv(
    "COACH_LOGIN_PASSWORD_HASH",
    "",
).strip()


def hash_share_token(token: str) -> str:
    return auth_hash_share_token(token)


def is_expired(iso_timestamp: str | None) -> bool:
    return auth_is_expired(iso_timestamp)


def init_auth_db(connection: sqlite3.Connection) -> None:
    auth_init_auth_db(connection)


def fetch_share_link_by_id(connection: sqlite3.Connection, share_link_id: int) -> dict[str, Any] | None:
    return auth_fetch_share_link_by_id(connection, share_link_id)


def fetch_share_link_by_token_hash(connection: sqlite3.Connection, token_hash: str) -> dict[str, Any] | None:
    return auth_fetch_share_link_by_token_hash(connection, token_hash)


def is_share_link_active(row: dict[str, Any]) -> bool:
    return auth_is_share_link_active(row)


def can_activate_share_link(row: dict[str, Any]) -> bool:
    return auth_can_activate_share_link(row)


def normalize_parent_share_scope(scope: str | None) -> str:
    return auth_normalize_parent_share_scope(scope)


def parent_share_scope_label(scope: str | None) -> str:
    return auth_parent_share_scope_label(scope)


def share_link_landing_path(row: dict[str, Any]) -> str:
    return auth_share_link_landing_path(row)


def build_parent_permissions(row: dict[str, Any]) -> dict[str, Any]:
    return auth_build_parent_permissions(row)


def is_safe_next_path(value: str | None) -> bool:
    return auth_is_safe_next_path(value)


def verify_coach_credentials(email: str, password: str) -> bool:
    return auth_verify_coach_credentials(
        email,
        password,
        coach_login_email=COACH_LOGIN_EMAIL,
        coach_login_password_hash=COACH_LOGIN_PASSWORD_HASH,
    )


def connect_results_db(db_path: Path) -> sqlite3.Connection:
    return infra_connect_results_db(
        db_path,
        init_results_db_fn=init_results_db,
        init_auth_db_fn=init_auth_db,
    )


def connect_hy3_db(db_path: Path) -> sqlite3.Connection:
    return infra_connect_hy3_db(db_path, init_hy3_db_fn=init_hy3_db)


def set_active_standards_db_path(db_path: Path) -> None:
    standards_set_active_standards_db_path(db_path)


def ensure_standards_db(db_path: Path) -> None:
    standards_ensure_standards_db(db_path)


def migrate_hy3_tables(*, results_db_path: Path, hy3_db_path: Path) -> None:
    infra_migrate_hy3_tables(
        results_db_path=results_db_path,
        hy3_db_path=hy3_db_path,
        connect_hy3_db_fn=connect_hy3_db,
    )


def compute_status(*, result_count: int, last_error: str | None) -> str:
    return shared_compute_status(result_count=result_count, last_error=last_error)


def hy3_display_name(row: dict[str, Any]) -> str:
    return hy3_service_display_name(row)


def hy3_summary_counts(connection: sqlite3.Connection) -> dict[str, int]:
    return hy3_service_summary_counts(connection)


def save_uploaded_hy3_files(upload_dir: Path, uploaded_files: list[Any]) -> list[Path]:
    return hy3_service_save_uploaded_hy3_files(upload_dir, uploaded_files)


def age_group_for_age(age: int | None) -> str | None:
    return shared_age_group_for_age(age)


def age_group_for_event_age(event_age: str | None) -> str | None:
    return shared_age_group_for_event_age(event_age)


def standards_gender(gender: str) -> str | None:
    return shared_standards_gender(gender)


def standards_course(course: str | None) -> str | None:
    return shared_standards_course(course)


def standards_event_name(result: dict[str, Any]) -> str | None:
    return shared_standards_event_name(result)


def normalize_illinois_event_name(event: str) -> str | None:
    return shared_normalize_illinois_event_name(event)


def illinois_age_label(age: int | None) -> str | None:
    return shared_illinois_age_label(age)


def season_label(season_id: int | str | None) -> str:
    return shared_season_label(season_id)


def event_sort_key(event_name: str) -> tuple[int, int]:
    return shared_event_sort_key(event_name)


def normalize_match_text(value: str | None) -> str:
    return shared_normalize_match_text(value)


def manual_spreadsheet_meet_filters(*, season_id: int, age_group: str) -> tuple[dict[str, Any], ...]:
    return shared_manual_spreadsheet_meet_filters(season_id=season_id, age_group=age_group)


def include_manual_spreadsheet_meet(
    *,
    filters: tuple[dict[str, Any], ...],
    meet_name: str | None,
    meet_date: str | None,
) -> bool:
    return shared_include_manual_spreadsheet_meet(filters=filters, meet_name=meet_name, meet_date=meet_date)


def likely_fmc_team_meet(meet_name: str | None) -> bool:
    return shared_likely_fmc_team_meet(meet_name)


def standard_context_text(result: dict[str, Any]) -> str:
    return shared_standard_context_text(result)


def resolve_standard_rule(result: dict[str, Any]) -> dict[str, Any] | None:
    return shared_resolve_standard_rule(result)


def load_national_standards() -> dict[tuple[str, str, str, str], list[dict[str, Any]]]:
    return standards_load_national_standards()


def load_illinois_standards() -> dict[tuple[str, str, str, str, str], dict[str, Any]]:
    return standards_load_illinois_standards()


def national_standards_payload() -> list[dict[str, Any]]:
    return standards_national_standards_payload()


def classify_illinois_qualifiers(result: dict[str, Any], gender: str) -> dict[str, Any]:
    return standards_classify_illinois_qualifiers(result, gender)


def spreadsheet_cut_rows(age: int | None, gender: str, columns: list[str], *, course: str = SPREADSHEET_COURSE) -> list[dict[str, Any]]:
    return standards_spreadsheet_cut_rows(age, gender, columns, course=course)


def spreadsheet_cell_payload(row: dict[str, Any], gender: str) -> dict[str, Any]:
    return standards_spreadsheet_cell_payload(row, gender)


def classify_standard(result: dict[str, Any], gender: str) -> dict[str, Any]:
    return standards_classify_standard(result, gender)


def available_seasons(connection: sqlite3.Connection) -> list[dict[str, Any]]:
    return swimmers_available_seasons(connection, season_label_fn=season_label)


def spreadsheet_columns(age_group: str, gender: str, *, course: str = SPREADSHEET_COURSE) -> list[str]:
    return standards_spreadsheet_columns(age_group, gender, course=course)


def spreadsheet_standard_rows(age_group: str, gender: str, columns: list[str], *, course: str = SPREADSHEET_COURSE) -> list[dict[str, Any]]:
    return standards_spreadsheet_standard_rows(age_group, gender, columns, course=course)


def build_spreadsheet_payload(
    connection: sqlite3.Connection,
    *,
    season_id: str = "",
    gender: str = "",
    age_group: str = "",
) -> dict[str, Any]:
    return spreadsheet_build_spreadsheet_payload(
        connection,
        season_id=season_id,
        gender=gender,
        age_group=age_group,
        spreadsheet_course=SPREADSHEET_COURSE,
        spreadsheet_course_code=SPREADSHEET_COURSE_CODE,
        fmc_team_meet_min_swimmers=FMC_TEAM_MEET_MIN_SWIMMERS,
        spreadsheet_columns_fn=spreadsheet_columns,
        spreadsheet_standard_rows_fn=spreadsheet_standard_rows,
        season_label_fn=season_label,
        manual_spreadsheet_meet_filters_fn=manual_spreadsheet_meet_filters,
        age_group_for_age_fn=age_group_for_age,
        include_manual_spreadsheet_meet_fn=include_manual_spreadsheet_meet,
        likely_fmc_team_meet_fn=likely_fmc_team_meet,
        standards_event_name_fn=standards_event_name,
        spreadsheet_cell_payload_fn=spreadsheet_cell_payload,
        illinois_age_label_fn=illinois_age_label,
        spreadsheet_cut_rows_fn=spreadsheet_cut_rows,
    )


def fetch_swimmer_summaries(
    connection: sqlite3.Connection,
    *,
    search: str = "",
    gender: str = "",
    age_group: str = "",
) -> list[dict[str, Any]]:
    return swimmers_fetch_swimmer_summaries(
        connection,
        search=search,
        gender=gender,
        age_group=age_group,
        compute_status_fn=compute_status,
        age_group_for_age_fn=age_group_for_age,
    )


def fetch_swimmer_detail(
    connection: sqlite3.Connection,
    swimmer_id: int,
    *,
    event_search: str = "",
    course: str = "",
    season_id: str = "",
    pb_only: bool = False,
) -> dict[str, Any] | None:
    return swimmers_fetch_swimmer_detail(
        connection,
        swimmer_id,
        event_search=event_search,
        course=course,
        season_id=season_id,
        pb_only=pb_only,
        compute_status_fn=compute_status,
        age_group_for_age_fn=age_group_for_age,
        classify_standard_fn=classify_standard,
        classify_illinois_qualifiers_fn=classify_illinois_qualifiers,
    )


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
        verify_coach_credentials_fn=verify_coach_credentials,
        is_safe_next_path_fn=is_safe_next_path,
        hash_share_token_fn=hash_share_token,
        share_link_landing_path_fn=share_link_landing_path,
        normalize_parent_share_scope_fn=normalize_parent_share_scope,
        parent_share_scope_label_fn=parent_share_scope_label,
        is_expired_fn=is_expired,
        available_seasons_fn=available_seasons,
        increment_share_link_usage_fn=auth_increment_share_link_usage,
        create_share_link_fn=auth_create_share_link,
        list_share_links_fn=auth_list_share_links,
        revoke_share_link_fn=auth_revoke_share_link,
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
        export_hy3_csv_fn=export_hy3_csv,
        csrf_enabled=bool(app.config.get("CSRF_ENABLED", True)),
    )


def create_app(
    db_path: Path = DEFAULT_DB_PATH,
    hy3_db_path: Path = DEFAULT_HY3_DB_PATH,
    standards_db_path: Path = DEFAULT_STANDARDS_DB_PATH,
) -> Flask:
    app = Flask(__name__, template_folder="templates", static_folder="static")
    configure_runtime_app(
        app,
        db_path=db_path,
        hy3_db_path=hy3_db_path,
        standards_db_path=standards_db_path,
        set_active_standards_db_path_fn=set_active_standards_db_path,
        ensure_standards_db_fn=ensure_standards_db,
        migrate_hy3_tables_fn=migrate_hy3_tables,
    )
    app.config.setdefault("CSRF_ENABLED", True)
    app.config.setdefault("LOGIN_RATE_LIMIT", "10/minute")
    app.config.setdefault("SHARE_ACCESS_RATE_LIMIT", "20/minute")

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
    app = create_app(Path(args.db), Path(args.hy3_db), Path(args.standards_db))
    app.run(host=args.host, port=args.port, debug=args.debug)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
