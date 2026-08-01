from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from flask import Flask, jsonify, redirect, render_template, request, url_for

from auditlog.service import record_audit_event
from infra.request_db import current_tenant, get_hy3_db, get_results_db
from shared.web_security import is_valid_csrf_request, request_json_object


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
    max_hy3_files: int = 20,
    hy3_stored_file_limit: int = 2_000,
    hy3_storage_limit_bytes: int = 512 * 1024 * 1024,
    limiter: Any | None = None,
    upload_rate_limit: str = "30/hour",
    api_import_rate_limit: str = "60/hour",
    csrf_enabled: bool = True,
) -> None:
    def limit(limit_value: str, *, methods: list[str]) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
        if limiter is None:
            return lambda function: function
        return limiter.limit(limit_value, methods=methods)

    def tenant_upload_dir() -> Path:
        return hy3_upload_dir / current_tenant().database_slug

    def public_import_rows(imports: list[dict[str, Any]]) -> list[dict[str, Any]]:
        public_rows: list[dict[str, Any]] = []
        for item in imports:
            public_item = dict(item)
            for key in ("input_path", "source_file"):
                public_item[key] = Path(str(public_item.get(key) or "")).name
            public_rows.append(public_item)
        return public_rows

    def format_datetime_label(value: str | None) -> str:
        if not value:
            return "—"
        try:
            parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except ValueError:
            return str(value)
        return f"{parsed:%H:%M} {parsed:%b} {parsed.day}"

    @app.get("/test/")
    def test_sandbox() -> str:
        connection = get_hy3_db()
        imports = [dict(row) for row in fetch_import_rows_fn(connection)]
        requested_source_name = request.args.get("source_file", "")
        source_file = ""
        for item in imports:
            item["imported_at_display"] = format_datetime_label(item.get("imported_at"))
            stored_source_file = str(item.get("source_file") or "")
            item["source_name"] = Path(stored_source_file).name
            if requested_source_name and item["source_name"] == requested_source_name:
                source_file = stored_source_file
            item["source_file"] = item["source_name"]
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
        requested_member_key = request.args.get("member_key", "")
        selected_member = next((member for member in members if member["member_key"] == requested_member_key), None)
        if selected_member is None and members:
            selected_member = members[0]
        selected_member_key = str(selected_member.get("member_key") or "") if selected_member else ""
        selected_records = [dict(row) for row in fetch_member_records_fn(connection, selected_member_key)] if selected_member_key else []
        for record in selected_records:
            record["source_name"] = Path(str(record.get("source_file") or "")).name
            record["source_file"] = record["source_name"]
        counts = hy3_summary_counts_fn(connection)
        return render_template(
            "test.html",
            counts=counts,
            imports=imports,
            members=members,
            selected_member=selected_member,
            selected_records=selected_records,
            search=request.args.get("search", ""),
            source_file=requested_source_name,
            selected_member_key=selected_member_key,
            upload_message=request.args.get("upload_message", ""),
        )

    @app.route("/upload/", methods=["GET", "POST"])
    @app.route("/test/upload/", methods=["GET", "POST"])
    @limit(upload_rate_limit, methods=["POST"])
    def hy3_upload() -> str:
        errors: list[str] = []
        imports: list[dict[str, Any]] = []
        saved_paths: list[str] = []
        if request.method == "POST":
            if not is_valid_csrf_request(enabled=csrf_enabled):
                return render_template("hy3_upload.html", errors=["Invalid request token."], imports=[], saved_paths=[]), 400
            uploaded_files = [item for item in request.files.getlist("hy3_files") if item is not None]
            try:
                paths = save_uploaded_hy3_files_fn(
                    tenant_upload_dir(),
                    uploaded_files,
                    max_files=max_hy3_files,
                    stored_file_limit=hy3_stored_file_limit,
                    storage_limit_bytes=hy3_storage_limit_bytes,
                )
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
                            upload_message="HY3 swimmers and available results have been imported.",
                            source_file=Path(str(imports[-1]["source_file"])).name,
                        )
                    )
            except ValueError as error:
                errors.append(str(error))
                record_audit_event(
                    "hy3.upload_failed",
                    f"HY3 upload failed: {error}",
                    category="data_import",
                    level="warning",
                    status_code=400,
                )
            except OSError:
                errors.append("The HY3 file could not be saved or imported.")
                record_audit_event(
                    "hy3.upload_failed",
                    "HY3 upload failed because the file could not be saved or imported.",
                    category="data_import",
                    level="warning",
                    status_code=400,
                )

        return render_template(
            "hy3_upload.html",
            errors=errors,
            imports=public_import_rows(imports),
            saved_paths=[Path(path).name for path in saved_paths],
        )

    @app.post("/api/hy3/import")
    @limit(api_import_rate_limit, methods=["POST"])
    def hy3_import() -> Any:
        if not is_valid_csrf_request(enabled=csrf_enabled):
            return jsonify({"error": "Invalid request token."}), 400
        payload = request_json_object()
        if payload is None:
            return jsonify({"error": "JSON body must be an object."}), 400
        raw_paths = payload.get("paths")
        if "csv_path" in payload:
            return jsonify({"error": "Server-side CSV paths are not supported."}), 400
        if not isinstance(raw_paths, list) or not raw_paths or any(not isinstance(item, str) or not item.strip() for item in raw_paths):
            return jsonify({"error": "Provide a JSON body with a non-empty 'paths' list of uploaded filenames."}), 400
        if len(raw_paths) > max_hy3_files:
            return jsonify({"error": f"Import no more than {max_hy3_files} HY3 files at a time."}), 400

        upload_root = tenant_upload_dir().resolve()
        input_paths: list[Path] = []
        seen_filenames: set[str] = set()
        for item in raw_paths:
            filename = Path(item.strip())
            if filename.name != item.strip() or filename.suffix.lower() != ".hy3":
                return jsonify({"error": "Each path must be the filename of an uploaded .hy3 file."}), 400
            if filename.name in seen_filenames:
                return jsonify({"error": "Each uploaded filename may only be imported once per request."}), 400
            seen_filenames.add(filename.name)
            unresolved_candidate = upload_root / filename.name
            if unresolved_candidate.is_symlink():
                return jsonify({"error": "Symbolic links are not valid HY3 uploads."}), 400
            candidate = unresolved_candidate.resolve()
            if not candidate.is_relative_to(upload_root):
                return jsonify({"error": "Input file is outside the upload directory."}), 400
            if not candidate.is_file():
                return jsonify({"error": f"Input file not found: {filename.name}"}), 404
            input_paths.append(candidate)

        connection = get_hy3_db()
        try:
            imports = import_hy3_paths_fn(
                connection,
                input_paths,
                roster_connection=get_results_db(),
                allowed_team_codes=current_tenant().team_codes,
            )
            record_audit_event(
                "hy3.api_imported",
                f"Imported {len(imports)} HY3 file(s) through the API.",
                category="data_import",
                metadata={
                    "files": [Path(str(item.get("source_file") or "")).name for item in imports],
                    "swimmer_rows": sum(int(item.get("imported_count") or 0) for item in imports),
                    "results_written": sum(int(item.get("results_written") or 0) for item in imports),
                },
            )
            return jsonify({"imports": public_import_rows(imports)})
        except FileNotFoundError as error:
            missing_name = Path(str(error.filename or "")).name
            record_audit_event(
                "hy3.api_import_failed",
                f"HY3 API import file was not found: {missing_name}",
                category="data_import",
                level="warning",
                status_code=404,
            )
            return jsonify({"error": f"Input file not found: {missing_name}"}), 404
        except OSError:
            record_audit_event(
                "hy3.api_import_failed",
                "HY3 API import failed because an uploaded file could not be read.",
                category="data_import",
                level="warning",
                status_code=400,
            )
            return jsonify({"error": "The uploaded HY3 file could not be read."}), 400
