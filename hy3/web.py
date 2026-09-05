from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Callable

from flask import Flask, jsonify, redirect, render_template, request, session, url_for

from auditlog.service import record_audit_event
from infra.request_db import current_tenant, get_results_db
from imports.repository import create_import_run, find_import_by_hash, list_import_runs, list_import_runs_by_ids
from imports.service import (
    import_meet_manager_path,
    preview_meet_file,
    resolve_hy3_swimmer,
    source_kind_for_path,
)
from hy3.importer import (
    UNAFFILIATED_TEAM_CODE,
    build_meet_id,
    build_member_key,
    import_hy3_paths,
)
from hy3.service import save_uploaded_hy3_files
from meets.repository import create_planned_meet, fetch_planned_meet, link_imported_meet, list_planned_meets
from meets.service import validate_meet_form
from shared.time_utils import normalize_match_text
from shared.web_security import is_valid_csrf_request, request_json_object


def register_hy3_routes(
    app: Flask,
    *,
    hy3_upload_dir: Path,
    max_hy3_files: int = 100,
    max_upload_bytes: int = 100 * 1024 * 1024,
    upload_bytes_per_second: int = 5 * 1024 * 1024,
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

    def actor_email() -> str:
        return str(session.get("coach_email") or session.get("admin_email") or "unknown")

    def matching_planned_meet_id(connection: Any, meet: Any) -> int | None:
        if meet is None or not meet.start_date:
            return None
        normalized_name = normalize_match_text(meet.name)
        for planned in list_planned_meets(connection):
            if planned.get("start_date") != meet.start_date:
                continue
            if normalized_name and normalize_match_text(str(planned.get("name") or "")) == normalized_name:
                return int(planned["planned_meet_id"])
        return None

    def upload_context(**extra: Any) -> dict[str, Any]:
        completed_ids = [
            int(value)
            for value in str(request.args.get("completed") or "").split(",")[:max_hy3_files]
            if value.isdigit()
        ]
        completed_runs = list_import_runs_by_ids(get_results_db(), completed_ids)
        completed_imports: list[dict[str, Any]] = []
        for item in completed_runs:
            completed_item = {
                "source_file": item["source_file"],
                "matched_count": item["matched_rows"],
                "created_profiles": item["created_profiles"],
                "unresolved_count": item["excluded_rows"],
                "identity_excluded_count": 0,
                "results_written": item["results_written"],
            }
            saved_path = tenant_upload_dir() / Path(str(item["source_file"])).name
            if saved_path.is_file():
                try:
                    completed_preview = preview_meet_file(
                        saved_path,
                        get_results_db(),
                        allowed_team_codes=set(current_tenant().team_codes),
                    )
                except (OSError, ValueError):
                    completed_preview = None
                if completed_preview is not None:
                    completed_item.update(
                        {
                            "recognized_count": int(item["matched_rows"]) + int(item["created_profiles"]),
                            "unaffiliated_decided_count": (
                                completed_preview["unaffiliated_count"]
                                - completed_preview["unaffiliated_attention_count"]
                            ),
                            "unaffiliated_unresolved_count": completed_preview["unaffiliated_attention_count"],
                            "other_team_ignored_count": completed_preview["other_team_ignored_count"],
                        }
                    )
            completed_imports.append(completed_item)
        selected_planned_meet_id = request.values.get("planned_meet_id", type=int)
        selected_planned_meet = (
            fetch_planned_meet(get_results_db(), selected_planned_meet_id)
            if selected_planned_meet_id is not None
            else None
        )
        if selected_planned_meet is None:
            selected_planned_meet_id = None
        context = {
            "errors": [],
            "previews": [],
            "imports": completed_imports,
            "planned_meets": list_planned_meets(get_results_db()),
            "import_history": list_import_runs(get_results_db()),
            "selected_planned_meet_id": selected_planned_meet_id,
            "selected_planned_meet": selected_planned_meet,
            "create_meet": str(request.values.get("create_meet") or "").lower() in {"1", "true", "yes", "on"},
            "max_upload_files": max_hy3_files,
            "max_upload_bytes": max_upload_bytes,
            "max_upload_mb": max_upload_bytes // (1024 * 1024),
            "upload_rate_mbps": upload_bytes_per_second // (1024 * 1024),
            "success_message": (
                "The results were added. Review the short summary below, then continue with the meet or Team Results."
                if completed_imports else ""
            ),
        }
        context.update(extra)
        previews = context["previews"]
        contextual_planned_meet = context["selected_planned_meet"]
        context["multiple_previews"] = len(previews) > 1
        for preview in previews:
            preview["selected_planned_meet"] = contextual_planned_meet if len(previews) == 1 else None
        return context

    @app.route("/upload/", methods=["GET", "POST"])
    @limit(upload_rate_limit, methods=["POST"])
    def hy3_upload() -> str | tuple[str, int]:
        get_results_db()
        if request.method == "GET":
            return render_template("hy3_upload.html", **upload_context())
        if not is_valid_csrf_request(enabled=csrf_enabled):
            return render_template(
                "hy3_upload.html",
                **upload_context(errors=["This upload form expired. Refresh the page and choose the files again."]),
            ), 400
        uploaded_files = [item for item in request.files.getlist("hy3_files") if item is not None]
        try:
            paths = save_uploaded_hy3_files(
                tenant_upload_dir(), uploaded_files, max_files=max_hy3_files,
                max_batch_bytes=max_upload_bytes,
                stored_file_limit=hy3_stored_file_limit, storage_limit_bytes=hy3_storage_limit_bytes,
            )
            previews = [
                preview_meet_file(path, get_results_db(), allowed_team_codes=set(current_tenant().team_codes))
                for path in paths
            ]
            for preview in previews:
                preview["previous_import"] = find_import_by_hash(get_results_db(), preview["source_hash"])
                preview["suggested_planned_meet_id"] = matching_planned_meet_id(
                    get_results_db(), preview.get("meet")
                )
            record_audit_event(
                "meet_file.upload_previewed",
                f"Prepared {len(previews)} meet file(s) for review.",
                category="data_import",
                metadata={"files": [preview["filename"] for preview in previews]},
            )
            return render_template("hy3_upload.html", **upload_context(previews=previews))
        except ValueError as error:
            message = str(error)
            if not any(term in message for term in ("HY3", "MDB", ".hy3", ".mdb", "ZIP", ".zip", "Upload", "archive", "Meet Manager")):
                message = "We could not read that meet file. Export a fresh HY3 or Meet Manager backup and try again."
            return render_template("hy3_upload.html", **upload_context(errors=[message])), 400
        except OSError:
            return render_template(
                "hy3_upload.html",
                **upload_context(errors=["The meet file could not be saved. Check that it still opens on your computer, then try again."]),
            ), 400

    @app.route("/upload/confirm", methods=["GET", "POST"])
    @limit(upload_rate_limit, methods=["POST"])
    def hy3_upload_confirm() -> Any:
        if request.method == "GET":
            return redirect(url_for("hy3_upload"))
        if not is_valid_csrf_request(enabled=csrf_enabled):
            return render_template(
                "hy3_upload.html",
                **upload_context(errors=["This import review expired. Upload the file again to continue."]),
            ), 400
        raw_filenames = request.form.getlist("filenames")
        if not raw_filenames:
            return render_template(
                "hy3_upload.html",
                **upload_context(errors=["No meet files were selected for import."]),
            ), 400
        imports: list[dict[str, Any]] = []
        import_run_ids: list[int] = []
        linked_planned_meet_ids: set[int] = set()
        timestamp = datetime.now(UTC).isoformat()
        results_connection = get_results_db()
        for index, raw_filename in enumerate(raw_filenames):
            filename = Path(raw_filename).name
            path = (tenant_upload_dir() / filename).resolve()
            upload_root = tenant_upload_dir().resolve()
            if not path.is_relative_to(upload_root) or not path.is_file() or path.suffix.lower() not in {".hy3", ".mdb"}:
                return render_template(
                    "hy3_upload.html",
                    **upload_context(errors=[f"The saved copy of {filename} is no longer available. Upload it again."]),
                ), 400
            preview = preview_meet_file(path, results_connection, allowed_team_codes=set(current_tenant().team_codes))
            source_kind = source_kind_for_path(path)
            mode = str(request.form.get(f"mode_{index}") or preview["mode"])
            if mode not in {"club", "external"}:
                mode = preview["mode"]
            selected_codes = {*current_tenant().team_codes, UNAFFILIATED_TEAM_CODE}

            decisions = {
                row["source_key"]: str(request.form.get(f"decision_{index}_{row['source_key']}") or "")
                for row in preview["review_rows"]
            }

            planned_value = str(request.form.get(f"planned_meet_id_{index}") or "").strip()
            planned_meet_id: int | None = None
            if planned_value.isdigit():
                planned_meet_id = int(planned_value)
                if fetch_planned_meet(results_connection, planned_meet_id) is None:
                    planned_meet_id = None
            elif planned_value == "new" and preview["meet"] is not None and preview["meet"].start_date:
                meet = preview["meet"]
                planned_meet_id = matching_planned_meet_id(results_connection, meet)
                if planned_meet_id is None:
                    try:
                        values = validate_meet_form(
                            {
                                "name": meet.name or Path(filename).stem,
                                "start_date": meet.start_date,
                                "end_date": meet.end_date,
                                "venue": meet.venue,
                                "course": meet.canonical_course or "",
                                "status": "open",
                            },
                            timestamp=timestamp,
                            actor=actor_email(),
                        )
                    except ValueError as error:
                        return render_template(
                            "hy3_upload.html",
                            **upload_context(
                                previews=[preview],
                                errors=[f"We could not create the planned meet: {error}"],
                            ),
                        ), 400
                    planned_meet_id = create_planned_meet(results_connection, values)

            def resolver(connection: Any, swimmer: Any) -> tuple[int | None, str]:
                resolution = resolve_hy3_swimmer(
                    connection, swimmer, mode=mode, decision=decisions.get(build_member_key(swimmer)),
                    imported_at=timestamp, actor=actor_email(), source_kind=source_kind,
                )
                return resolution.swimmer_id, resolution.status

            try:
                if source_kind == "meet_manager":
                    imported = import_meet_manager_path(
                        results_connection,
                        path,
                        imported_at=timestamp,
                        allowed_team_codes=selected_codes,
                        include_all_teams=mode == "external",
                        identity_resolver_fn=resolver,
                    )
                else:
                    imported = import_hy3_paths(
                        results_connection, [path], roster_connection=results_connection,
                        allowed_team_codes=selected_codes, include_all_teams=mode == "external",
                        identity_resolver_fn=resolver,
                    )[0]
            except (ValueError, OSError):
                message = f"We could not finish importing {filename}. The saved file was kept so you can try again."
                create_import_run(
                    results_connection,
                    {
                        "source_kind": source_kind, "source_file": filename, "source_hash": preview["source_hash"],
                        "meet_name": preview["meet"].name if preview["meet"] else None,
                        "meet_start_date": preview["meet"].start_date if preview["meet"] else None,
                        "mode": mode, "status": "failed", "planned_meet_id": planned_meet_id,
                        "error_message": message, "created_at": timestamp, "created_by": actor_email(),
                    },
                )
                return render_template("hy3_upload.html", **upload_context(errors=[message])), 400

            if planned_meet_id is not None and preview["meet"] is not None:
                link_imported_meet(
                    results_connection, planned_meet_id=planned_meet_id,
                    imported_meet_id=build_meet_id(preview["meet"]), source_file=str(path.resolve()),
                    linked_at=timestamp, actor=actor_email(),
                )
                linked_planned_meet_ids.add(planned_meet_id)
            import_run_ids.append(create_import_run(
                results_connection,
                {
                    "source_kind": source_kind, "source_file": filename, "source_hash": preview["source_hash"],
                    "meet_name": preview["meet"].name if preview["meet"] else None,
                    "meet_start_date": preview["meet"].start_date if preview["meet"] else None,
                    "mode": mode, "status": "completed", "planned_meet_id": planned_meet_id,
                    "swimmer_rows": imported.get("source_count", 0),
                    "matched_rows": imported.get("matched_count", 0),
                    "created_profiles": imported.get("created_profiles", 0),
                    "excluded_rows": imported.get("identity_excluded_count", 0) + imported.get("unresolved_count", 0),
                    "results_written": imported.get("results_written", 0),
                    "created_at": timestamp, "created_by": actor_email(), "completed_at": timestamp,
                },
            ))
            imports.append(imported)

        record_audit_event(
            "meet_file.upload_imported",
            f"Imported {len(imports)} meet file(s).",
            category="data_import",
            metadata={
                "files": [Path(str(item.get("source_file") or "")).name for item in imports],
                "results_written": sum(int(item.get("results_written") or 0) for item in imports),
            },
        )
        redirect_values: dict[str, Any] = {
            "completed": ",".join(str(value) for value in import_run_ids),
        }
        if len(linked_planned_meet_ids) == 1:
            redirect_values["planned_meet_id"] = next(iter(linked_planned_meet_ids))
        return redirect(url_for("hy3_upload", **redirect_values))

    @app.get("/upload/review/<path:filename>")
    def hy3_upload_review(filename: str) -> str | tuple[str, int]:
        safe_name = Path(filename).name
        path = (tenant_upload_dir() / safe_name).resolve()
        upload_root = tenant_upload_dir().resolve()
        if safe_name != filename or not path.is_relative_to(upload_root) or not path.is_file():
            return render_template(
                "hy3_upload.html",
                **upload_context(errors=["That saved meet file is no longer available. Upload a new copy to continue."]),
            ), 404
        try:
            if path.suffix.lower() not in {".hy3", ".mdb"}:
                raise ValueError("Unsupported saved meet file.")
            preview = preview_meet_file(path, get_results_db(), allowed_team_codes=set(current_tenant().team_codes))
            preview["previous_import"] = find_import_by_hash(get_results_db(), preview["source_hash"])
            planned_meet_id = request.args.get("planned_meet_id", type=int)
            if planned_meet_id is None and preview["previous_import"]:
                planned_meet_id = preview["previous_import"].get("planned_meet_id")
            planned_meet = (
                fetch_planned_meet(get_results_db(), int(planned_meet_id))
                if planned_meet_id is not None else None
            )
            return render_template(
                "hy3_upload.html",
                **upload_context(
                    previews=[preview],
                    reviewing_existing=True,
                    selected_planned_meet_id=(int(planned_meet_id) if planned_meet else None),
                    selected_planned_meet=planned_meet,
                ),
            )
        except (ValueError, OSError):
            return render_template(
                "hy3_upload.html",
                **upload_context(errors=["The saved meet file can no longer be read. Export and upload a fresh HY3 or Meet Manager copy."]),
            ), 400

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

        connection = get_results_db()
        try:
            imports = import_hy3_paths(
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
