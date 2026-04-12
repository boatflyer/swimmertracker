from __future__ import annotations

import argparse
import os
import sqlite3
from datetime import timedelta
from pathlib import Path
from typing import Any

from flask import Flask, g, jsonify, redirect, render_template, request, url_for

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
from hy3.service import (
    hy3_display_name as hy3_service_display_name,
    hy3_summary_counts as hy3_service_summary_counts,
    save_uploaded_hy3_files as hy3_service_save_uploaded_hy3_files,
)
from spreadsheet.service import build_spreadsheet_payload as spreadsheet_build_spreadsheet_payload
from swimmers.service import (
    available_seasons as swimmers_available_seasons,
    fetch_swimmer_detail as swimmers_fetch_swimmer_detail,
    fetch_swimmer_summaries as swimmers_fetch_swimmer_summaries,
)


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


def create_app(
    db_path: Path = DEFAULT_DB_PATH,
    hy3_db_path: Path = DEFAULT_HY3_DB_PATH,
    standards_db_path: Path = DEFAULT_STANDARDS_DB_PATH,
) -> Flask:
    app = Flask(__name__, template_folder="templates", static_folder="static")
    app.secret_key = os.getenv("SWIMRESULTS_SECRET_KEY", "swimresults-local-dev-secret")
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    app.config["SESSION_COOKIE_SECURE"] = False
    app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(hours=12)
    app.config["DB_PATH"] = str(db_path)
    app.config["RESULTS_DB_PATH"] = str(db_path)
    app.config["HY3_DB_PATH"] = str(hy3_db_path)
    app.config["STANDARDS_DB_PATH"] = str(standards_db_path)
    set_active_standards_db_path(Path(app.config["STANDARDS_DB_PATH"]))
    ensure_standards_db(Path(app.config["STANDARDS_DB_PATH"]))
    migrate_hy3_tables(results_db_path=Path(app.config["RESULTS_DB_PATH"]), hy3_db_path=Path(app.config["HY3_DB_PATH"]))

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
    )

    @app.get("/")
    def index() -> str:
        return render_template("index.html")

    @app.get("/spreadsheet")
    def spreadsheet() -> str:
        return render_template("spreadsheet.html")

    @app.get("/test/")
    def test_sandbox() -> str:
        connection = connect_hy3_db(Path(app.config["HY3_DB_PATH"]))
        try:
            imports = [dict(row) for row in fetch_import_rows(connection)]
            source_file = request.args.get("source_file", "")
            members = [dict(row) for row in fetch_member_summaries(connection, search=request.args.get("search", ""), source_file=source_file)]
            for member in members:
                member["display_name"] = hy3_display_name(member)
            selected_member_key = request.args.get("member_key", "") or (members[0]["member_key"] if members else "")
            selected_member = next((member for member in members if member["member_key"] == selected_member_key), None)
            selected_records = [dict(row) for row in fetch_member_records(connection, selected_member_key)] if selected_member_key else []
            counts = hy3_summary_counts(connection)
            return render_template(
                "test.html",
                counts=counts,
                imports=imports,
                members=members,
                selected_member=selected_member,
                selected_records=selected_records,
                search=request.args.get("search", ""),
                source_file=source_file,
                selected_member_key=selected_member_key,
                upload_message=request.args.get("upload_message", ""),
            )
        finally:
            connection.close()

    @app.route("/test/upload/", methods=["GET", "POST"])
    def test_upload() -> str:
        errors: list[str] = []
        imports: list[dict[str, Any]] = []
        saved_paths: list[str] = []
        if request.method == "POST":
            uploaded_files = [item for item in request.files.getlist("hy3_files") if item is not None]
            try:
                paths = save_uploaded_hy3_files(HY3_UPLOAD_DIR, uploaded_files)
                connection = connect_hy3_db(Path(app.config["HY3_DB_PATH"]))
                roster_connection = connect_results_db(Path(app.config["RESULTS_DB_PATH"]))
                try:
                    imports = import_hy3_paths(connection, paths, roster_connection=roster_connection)
                finally:
                    roster_connection.close()
                    connection.close()
                saved_paths = [str(path) for path in paths]
                if imports:
                    imported_total = sum(int(item["imported_count"]) for item in imports)
                    excluded_total = sum(int(item["excluded_count"]) for item in imports)
                    return redirect(
                        url_for(
                            "test_sandbox",
                            upload_message=f"Imported {imported_total} FMC HY3 roster rows and filtered out {excluded_total} non-FMC rows.",
                            source_file=str(imports[-1]["source_file"]),
                        )
                    )
            except (OSError, ValueError) as error:
                errors.append(str(error))

        return render_template("test_upload.html", errors=errors, imports=imports, saved_paths=saved_paths)

    @app.get("/api/swimmers")
    def swimmers() -> Any:
        connection = connect_results_db(Path(app.config["RESULTS_DB_PATH"]))
        try:
            payload = fetch_swimmer_summaries(
                connection,
                search=request.args.get("search", ""),
                gender=request.args.get("gender", ""),
                age_group=request.args.get("age_group", ""),
            )
            return jsonify({"swimmers": payload})
        finally:
            connection.close()

    @app.get("/api/national-standards")
    def national_standards() -> Any:
        return jsonify({"standards": national_standards_payload()})

    @app.get("/api/spreadsheet/options")
    def spreadsheet_options() -> Any:
        connection = connect_results_db(Path(app.config["RESULTS_DB_PATH"]))
        try:
            parent_permissions = getattr(g, "parent_permissions", None)
            if parent_permissions and parent_permissions["scope"] == PARENT_SHARE_SCOPE_SPREADSHEET_GROUP:
                return jsonify(
                    {
                        "seasons": [
                            {
                                "id": parent_permissions["allowed_season_id"],
                                "label": season_label(parent_permissions["allowed_season_id"]),
                            }
                        ],
                        "genders": [
                            {
                                "value": parent_permissions["allowed_gender"],
                                "label": "Male" if parent_permissions["allowed_gender"] == "M" else "Female",
                            }
                        ],
                        "age_groups": [parent_permissions["allowed_age_group"]],
                    }
                )
            return jsonify(
                {
                    "seasons": available_seasons(connection),
                    "genders": [{"value": "M", "label": "Male"}, {"value": "F", "label": "Female"}],
                    "age_groups": AGE_GROUPS,
                }
            )
        finally:
            connection.close()

    @app.get("/api/spreadsheet")
    def spreadsheet_data() -> Any:
        connection = connect_results_db(Path(app.config["RESULTS_DB_PATH"]))
        try:
            parent_permissions = getattr(g, "parent_permissions", None)
            season_id = request.args.get("season_id", "")
            gender = request.args.get("gender", "")
            age_group = request.args.get("age_group", "")
            if parent_permissions and parent_permissions["scope"] == PARENT_SHARE_SCOPE_SPREADSHEET_GROUP:
                season_id = str(parent_permissions["allowed_season_id"])
                gender = parent_permissions["allowed_gender"]
                age_group = parent_permissions["allowed_age_group"]
            payload = build_spreadsheet_payload(
                connection,
                season_id=season_id,
                gender=gender,
                age_group=age_group,
            )
            return jsonify(payload)
        finally:
            connection.close()

    @app.get("/api/swimmers/<int:swimmer_id>")
    def swimmer_detail(swimmer_id: int) -> Any:
        connection = connect_results_db(Path(app.config["RESULTS_DB_PATH"]))
        try:
            payload = fetch_swimmer_detail(
                connection,
                swimmer_id,
                event_search=request.args.get("event_search", ""),
                course=request.args.get("course", ""),
                season_id=request.args.get("season_id", ""),
                pb_only=request.args.get("pb_only", "").lower() in {"1", "true", "yes", "on"},
            )
            if payload is None:
                return jsonify({"error": "Swimmer not found"}), 404
            return jsonify(payload)
        finally:
            connection.close()

    @app.post("/api/hy3/import")
    def hy3_import() -> Any:
        payload = request.get_json(silent=True) or {}
        raw_paths = payload.get("paths")
        csv_path_raw = payload.get("csv_path")
        if not isinstance(raw_paths, list) or not raw_paths or any(not isinstance(item, str) or not item.strip() for item in raw_paths):
            return jsonify({"error": "Provide a JSON body with a non-empty 'paths' list."}), 400
        if csv_path_raw is not None and (not isinstance(csv_path_raw, str) or not csv_path_raw.strip()):
            return jsonify({"error": "If provided, 'csv_path' must be a non-empty string."}), 400

        connection = connect_hy3_db(Path(app.config["HY3_DB_PATH"]))
        roster_connection = connect_results_db(Path(app.config["RESULTS_DB_PATH"]))
        try:
            imports = import_hy3_paths(connection, [Path(item) for item in raw_paths], roster_connection=roster_connection)
            csv_exported = None
            if csv_path_raw:
                csv_path = Path(csv_path_raw)
                csv_exported = {
                    "path": str(csv_path),
                    "row_count": export_hy3_csv(
                        connection,
                        csv_path,
                        source_files=[str(item["source_file"]) for item in imports],
                    ),
                }
            return jsonify({"imports": imports, "csv_exported": csv_exported})
        except FileNotFoundError as error:
            return jsonify({"error": f"Input file not found: {error.filename}"}), 404
        except OSError as error:
            return jsonify({"error": str(error)}), 400
        finally:
            roster_connection.close()
            connection.close()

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
