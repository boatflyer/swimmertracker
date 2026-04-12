from __future__ import annotations

import secrets
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from flask import Flask, jsonify, redirect, render_template, request, session, url_for


def register_hy3_routes(
    app: Flask,
    *,
    hy3_upload_dir: Path,
    connect_hy3_db_fn: Callable[[Path], Any],
    connect_results_db_fn: Callable[[Path], Any],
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
        connection = connect_hy3_db_fn(Path(app.config["HY3_DB_PATH"]))
        try:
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
        finally:
            connection.close()

    @app.route("/test/upload/", methods=["GET", "POST"])
    def test_upload() -> str:
        errors: list[str] = []
        imports: list[dict[str, Any]] = []
        saved_paths: list[str] = []
        if request.method == "POST":
            if not is_valid_csrf():
                return render_template("test_upload.html", errors=["Invalid request token."], imports=[], saved_paths=[]), 400
            uploaded_files = [item for item in request.files.getlist("hy3_files") if item is not None]
            try:
                paths = save_uploaded_hy3_files_fn(hy3_upload_dir, uploaded_files)
                connection = connect_hy3_db_fn(Path(app.config["HY3_DB_PATH"]))
                roster_connection = connect_results_db_fn(Path(app.config["RESULTS_DB_PATH"]))
                try:
                    imports = import_hy3_paths_fn(connection, paths, roster_connection=roster_connection)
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

    @app.post("/api/hy3/import")
    def hy3_import() -> Any:
        payload = request.get_json(silent=True) or {}
        raw_paths = payload.get("paths")
        csv_path_raw = payload.get("csv_path")
        if not isinstance(raw_paths, list) or not raw_paths or any(not isinstance(item, str) or not item.strip() for item in raw_paths):
            return jsonify({"error": "Provide a JSON body with a non-empty 'paths' list."}), 400
        if csv_path_raw is not None and (not isinstance(csv_path_raw, str) or not csv_path_raw.strip()):
            return jsonify({"error": "If provided, 'csv_path' must be a non-empty string."}), 400

        connection = connect_hy3_db_fn(Path(app.config["HY3_DB_PATH"]))
        roster_connection = connect_results_db_fn(Path(app.config["RESULTS_DB_PATH"]))
        try:
            imports = import_hy3_paths_fn(connection, [Path(item) for item in raw_paths], roster_connection=roster_connection)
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
            return jsonify({"imports": imports, "csv_exported": csv_exported})
        except FileNotFoundError as error:
            return jsonify({"error": f"Input file not found: {error.filename}"}), 404
        except OSError as error:
            return jsonify({"error": str(error)}), 400
        finally:
            roster_connection.close()
            connection.close()
