from __future__ import annotations

import secrets
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from flask import Flask, jsonify, redirect, render_template, request, session, url_for

from auditlog.service import record_audit_event
from infra.request_db import current_tenant, get_hy3_db, get_results_db


def register_hy3_routes(
    app: Flask,
    *,
    hy3_upload_dir: Path,
    fetch_import_rows_fn: Callable[[Any], Any],
    fetch_member_summaries_fn: Callable[..., Any],
    fetch_member_records_fn: Callable[[Any, str], Any],
    hy3_display_name_fn: Callable[[dict[str, Any]], str],
    hy3_summary_counts_fn: Callable[[Any], dict[str, int]],
    save_uploaded_hy3_files_fn: Callable[[Path, list[Any]], list[Path]],
    import_hy3_paths_fn: Callable[..., list[dict[str, Any]]],
    export_hy3_csv_fn: Callable[..., int],
    csrf_enabled: bool = True,
) -> None:
    def format_datetime_label(value: str | None) -> str:
        if not value:
            return "—"
        try:
            parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except ValueError:
            return str(value)
        return f"{parsed:%H:%M} {parsed:%b} {parsed.day}"

    def is_valid_csrf() -> bool:
        if not csrf_enabled:
            return True
        expected = session.get("csrf_token")
        provided = request.form.get("csrf_token", "")
        if not isinstance(expected, str) or not expected:
            return False
        if not provided:
            return False
        return secrets.compare_digest(expected, provided)

    @app.get("/test/")
    def test_sandbox() -> str:
        connection = get_hy3_db()
        imports = [dict(row) for row in fetch_import_rows_fn(connection)]
        for item in imports:
            item["imported_at_display"] = format_datetime_label(item.get("imported_at"))
        source_file = request.args.get("source_file", "")
        members = [
            dict(row)
            for row in fetch_member_summaries_fn(
                connection,
                search=request.args.get("search", ""),
                source_file=source_file,
            )
        ]
        for member in members:
            member["display_name"] = hy3_display_name_fn(member)
            member["last_imported_at_display"] = format_datetime_label(member.get("last_imported_at"))
        selected_member_key = request.args.get("member_key", "") or (members[0]["member_key"] if members else "")
        selected_member = next((member for member in members if member["member_key"] == selected_member_key), None)
        selected_records = [dict(row) for row in fetch_member_records_fn(connection, selected_member_key)] if selected_member_key else []
        for record in selected_records:
            record["source_name"] = Path(str(record.get("source_file") or "")).name
        counts = hy3_summary_counts_fn(connection)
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

    @app.route("/upload/", methods=["GET", "POST"])
    @app.route("/test/upload/", methods=["GET", "POST"])
    def hy3_upload() -> str:
        errors: list[str] = []
        imports: list[dict[str, Any]] = []
        saved_paths: list[str] = []
        if request.method == "POST":
            if not is_valid_csrf():
                return render_template("hy3_upload.html", errors=["Invalid request token."], imports=[], saved_paths=[]), 400
            uploaded_files = [item for item in request.files.getlist("hy3_files") if item is not None]
            try:
                paths = save_uploaded_hy3_files_fn(hy3_upload_dir, uploaded_files)
                imports = import_hy3_paths_fn(
                    get_hy3_db(),
                    paths,
                    roster_connection=get_results_db(),
                    allowed_team_codes=current_tenant().team_codes,
                )
                saved_paths = [str(path) for path in paths]
                if imports:
                    record_audit_event(
                        "hy3.upload_imported",
                        f"Uploaded and imported {len(imports)} HY3 file(s).",
                        category="data_import",
                        metadata={
                            "files": [Path(str(item.get("source_file") or "")).name for item in imports],
                            "swimmer_rows": sum(int(item.get("imported_count") or 0) for item in imports),
                            "results_written": sum(int(item.get("results_written") or 0) for item in imports),
                        },
                    )
                    return redirect(
                        url_for(
                            "test_sandbox",
                            upload_message="Profiles have been imported.",
                            source_file=str(imports[-1]["source_file"]),
                        )
                    )
            except (OSError, ValueError) as error:
                errors.append(str(error))
                record_audit_event(
                    "hy3.upload_failed",
                    f"HY3 upload failed: {error}",
                    category="data_import",
                    level="warning",
                    status_code=400,
                )

        return render_template("hy3_upload.html", errors=errors, imports=imports, saved_paths=saved_paths)

    @app.post("/api/hy3/import")
    def hy3_import() -> Any:
        payload = request.get_json(silent=True) or {}
        raw_paths = payload.get("paths")
        csv_path_raw = payload.get("csv_path")
        if not isinstance(raw_paths, list) or not raw_paths or any(not isinstance(item, str) or not item.strip() for item in raw_paths):
            return jsonify({"error": "Provide a JSON body with a non-empty 'paths' list."}), 400
        if csv_path_raw is not None and (not isinstance(csv_path_raw, str) or not csv_path_raw.strip()):
            return jsonify({"error": "If provided, 'csv_path' must be a non-empty string."}), 400

        connection = get_hy3_db()
        try:
            imports = import_hy3_paths_fn(
                connection,
                [Path(item) for item in raw_paths],
                roster_connection=get_results_db(),
                allowed_team_codes=current_tenant().team_codes,
            )
            csv_exported = None
            if csv_path_raw:
                csv_path = Path(csv_path_raw)
                csv_exported = {
                    "path": str(csv_path),
                    "row_count": export_hy3_csv_fn(
                        connection,
                        csv_path,
                        source_files=[str(item["source_file"]) for item in imports],
                    ),
                }
            record_audit_event(
                "hy3.api_imported",
                f"Imported {len(imports)} HY3 file(s) through the API.",
                category="data_import",
                metadata={
                    "files": [Path(str(item.get("source_file") or "")).name for item in imports],
                    "swimmer_rows": sum(int(item.get("imported_count") or 0) for item in imports),
                    "results_written": sum(int(item.get("results_written") or 0) for item in imports),
                    "csv_exported": bool(csv_exported),
                },
            )
            return jsonify({"imports": imports, "csv_exported": csv_exported})
        except FileNotFoundError as error:
            record_audit_event(
                "hy3.api_import_failed",
                f"HY3 API import file was not found: {Path(str(error.filename or '')).name}",
                category="data_import",
                level="warning",
                status_code=404,
            )
            return jsonify({"error": f"Input file not found: {error.filename}"}), 404
        except OSError as error:
            record_audit_event(
                "hy3.api_import_failed",
                f"HY3 API import failed: {error}",
                category="data_import",
                level="warning",
                status_code=400,
            )
            return jsonify({"error": str(error)}), 400
