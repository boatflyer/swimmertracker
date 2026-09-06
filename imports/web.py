from __future__ import annotations

from auditlog.service import record_audit_event
from datetime import datetime
from time import perf_counter
import json
from pathlib import Path
from typing import Any, Callable

from flask import make_response, abort, Flask, jsonify, redirect, render_template, request, session, url_for

from infra.request_db import current_tenant, get_results_db
from imports.repository import find_import_by_hash, latest_completed_review, list_import_runs, list_import_runs_by_ids, enqueue_job, fetch_job, list_jobs, transition_job, fetch_job_for_path
from imports.models import PARSER_VERSION
from imports.service import file_sha256
from infra.transactions import transaction
from imports.worker import timestamp
from imports.application import completed_summary
from imports.upload import save_uploaded_meet_files
from meets.repository import fetch_planned_meet, list_planned_meets
from shared.time_utils import normalize_match_text
from shared.web_security import is_valid_csrf_request, request_json_object


def register_import_routes(
    app: Flask,
    *,
    import_upload_dir: Path,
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
    def render_page(template, **context):
        started=perf_counter()
        response=make_response(render_template(template,**context))
        response.headers['Server-Timing']=f'render;dur={(perf_counter()-started)*1000:.2f}'
        return response

    def limit(limit_value: str, *, methods: list[str]) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
        if limiter is None:
            return lambda function: function
        return limiter.limit(limit_value, methods=methods)

    def tenant_upload_dir() -> Path:
        return import_upload_dir / current_tenant().database_slug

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
        from types import SimpleNamespace
        if isinstance(meet, dict):
            meet = SimpleNamespace(**meet)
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
        completed_imports = [completed_summary(item) for item in completed_runs if item["status"] == "completed"]
        selected_planned_meet_id = request.values.get("planned_meet_id", type=int)
        selected_planned_meet = (
            fetch_planned_meet(get_results_db(), selected_planned_meet_id)
            if selected_planned_meet_id is not None
            else None
        )
        if selected_planned_meet is None:
            selected_planned_meet_id = None
        context = {
            "jobs": list_jobs(get_results_db(), current_tenant().database_slug),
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
    def import_upload() -> str | tuple[str, int]:
        get_results_db()
        if request.method == "GET":
            return render_page("import_upload.html", **upload_context())
        received_at=perf_counter()
        if not is_valid_csrf_request(enabled=csrf_enabled):
            return render_page(
                "import_upload.html",
                **upload_context(errors=["This upload form expired. Refresh the page and choose the files again."]),
            ), 400
        uploaded_files = [item for item in request.files.getlist("hy3_files") if item is not None]
        receive_ms=round((perf_counter()-received_at)*1000,2)
        storage_started=perf_counter()
        try:
            paths = save_uploaded_meet_files(
                tenant_upload_dir(), uploaded_files, max_files=max_hy3_files,
                max_batch_bytes=max_upload_bytes,
                stored_file_limit=hy3_stored_file_limit, storage_limit_bytes=hy3_storage_limit_bytes,
            )
            storage_ms=round((perf_counter()-storage_started)*1000,2)
            job_ids = []
            hashes={}
            hash_times={}
            for path in paths:
                started=perf_counter()
                hashes[path]=file_sha256(path)
                hash_times[path]=round((perf_counter()-started)*1000,2)
            duplicate_paths = []
            with transaction(get_results_db()):
                for path in paths:
                    job = enqueue_job(get_results_db(), namespace=current_tenant().database_slug, path=path,
                        source_hash=hashes[path], parser_version=PARSER_VERSION, actor=actor_email(),
                        context={"timings":{"batch_receive_ms":receive_ms,"batch_storage_extract_ms":storage_ms,"hash_ms":hash_times[path]},
                                 "team_codes": list(current_tenant().team_codes),
                                 "planned_meet_id": request.form.get("planned_meet_id"),
                                 "create_meet": request.form.get("create_meet")}, timestamp=timestamp())
                    job_ids.append(job["job_id"])
                    if str(path.resolve()) != job["source_file"]:
                        duplicate_paths.append(path)
            for path in duplicate_paths:
                path.unlink(missing_ok=True)
            target = url_for("import_jobs_page", ids=",".join(map(str, job_ids)))
            if request.headers.get("X-Import-Upload") == "1":
                return jsonify(location=target), 202
            return redirect(target, code=303)
        except ValueError as error:
            message = str(error)
            if not any(term in message for term in ("HY3", "MDB", ".hy3", ".mdb", "ZIP", ".zip", "Upload", "archive", "Meet Manager")):
                message = "We could not read that meet file. Export a fresh HY3 or Meet Manager backup and try again."
            return render_page("import_upload.html", **upload_context(errors=[message])), 400
        except OSError:
            return render_page(
                "import_upload.html",
                **upload_context(errors=["The meet file could not be saved. Check that it still opens on your computer, then try again."]),
            ), 400

    @app.route("/upload/confirm", methods=["GET", "POST"])
    @limit(upload_rate_limit, methods=["POST"])
    def import_upload_confirm() -> Any:
        if request.method == "GET":
            return redirect(url_for("import_upload"))
        if not is_valid_csrf_request(enabled=csrf_enabled):
            return render_page(
                "import_upload.html",
                **upload_context(errors=["This import review expired. Upload the file again to continue."]),
            ), 400
        raw_filenames = request.form.getlist("filenames")
        if not raw_filenames:
            return render_page(
                "import_upload.html",
                **upload_context(errors=["No meet files were selected for import."]),
            ), 400
        ids = []
        try:
            with transaction(get_results_db()):
                for index, filename in enumerate(raw_filenames):
                    if Path(filename).name != filename:
                        raise ValueError("Choose a saved result file.")
                    job = fetch_job_for_path(get_results_db(), current_tenant().database_slug, tenant_upload_dir() / filename)
                    if job is None:
                        raise ValueError("That saved file is no longer available. Upload it again.")
                    if job["status"] == "needs_review":
                        decisions = {"_reviewed_by": actor_email(), "mode_0": request.form.get(f"mode_{index}", ""),
                                     "planned_meet_id_0": request.form.get(f"planned_meet_id_{index}", "")}
                        prefix = f"decision_{index}_"
                        decisions.update({"decision_0_" + key[len(prefix):]: value for key, value in request.form.items() if key.startswith(prefix)})
                        transition_job(get_results_db(), current_tenant().database_slug, job["job_id"], action="confirm",
                                       decisions=decisions, timestamp=timestamp())
                    elif job["status"] not in {"ready", "importing", "completed"}:
                        raise ValueError("Wait until this file is ready to review.")
                    ids.append(job["job_id"])
        except ValueError as error:
            return render_page("import_upload.html", **upload_context(errors=[str(error)])), 400
        return redirect(url_for("import_jobs_page", ids=",".join(map(str, ids))))

    @app.get("/upload/jobs")
    def import_jobs_page():
        ids = [int(value) for value in request.args.get("ids", "").split(",")[:max_hy3_files] if value.isdigit()]
        jobs = [fetch_job(get_results_db(), current_tenant().database_slug, job_id) for job_id in ids]
        if not jobs or any(job is None for job in jobs):
            abort(404)
        if all(job["status"] == "completed" for job in jobs):
            return redirect(url_for("import_upload", completed=",".join(str(job["completed_run_id"]) for job in jobs)))
        if all(job["status"] == "needs_review" for job in jobs):
            previews = []
            for job in jobs:
                preview = json.loads(job["preview_json"])
                preview["previous_import"] = find_import_by_hash(get_results_db(), job["source_hash"])
                preview["suggested_planned_meet_id"] = matching_planned_meet_id(get_results_db(), preview.get("meet"))
                previews.append(preview)
            context = json.loads(jobs[0]["context_json"])
            planned_id = context.get("planned_meet_id")
            planned = fetch_planned_meet(get_results_db(), int(planned_id)) if str(planned_id).isdigit() else None
            return render_page("import_upload.html", **upload_context(previews=previews,
                selected_planned_meet=planned, selected_planned_meet_id=planned_id if planned else None,
                create_meet=bool(context.get("create_meet"))))
        return render_page("import_jobs.html", jobs=public_import_rows(jobs))

    @app.post("/upload/jobs/<int:job_id>/<action>")
    def import_job_action(job_id, action):
        if not is_valid_csrf_request(enabled=csrf_enabled):
            return jsonify(error="Invalid request token."), 400
        if action not in {"cancel", "retry", "reprocess"}:
            abort(404)
        try:
            with transaction(get_results_db()):
                job = fetch_job(get_results_db(),current_tenant().database_slug,job_id)
                if job is None:
                    raise LookupError()
                if action == 'reprocess' and job['parser_version'] != PARSER_VERSION:
                    path = Path(job['source_file'])
                    if not path.is_file():
                        raise ValueError('Upload the original file again to read it with the updated reader.')
                    job = enqueue_job(get_results_db(),namespace=current_tenant().database_slug,path=path,
                        source_hash=file_sha256(path),parser_version=PARSER_VERSION,actor=actor_email(),
                        context={**json.loads(job['context_json']),'auto_confirm':False},timestamp=timestamp())
                    job_id=job['job_id']
                else:
                    transition_job(get_results_db(), current_tenant().database_slug, job_id, action=action,
                                   decisions={}, timestamp=timestamp())
        except LookupError:
            abort(404)
        except ValueError as error:
            return jsonify(error=str(error)), 409
        return redirect(url_for("import_jobs_page", ids=job_id))

    @app.get("/upload/review/<path:filename>")
    def import_upload_review(filename: str) -> str | tuple[str, int]:
        safe_name = Path(filename).name
        if safe_name != filename:
            return render_page("import_upload.html", **upload_context(errors=["That saved upload could not be found."])), 404
        saved = latest_completed_review(get_results_db(), safe_name)
        if saved is not None:
            preview = json.loads(saved.get("review_json") or "{}")
            planned_id = saved.get("planned_meet_id")
            planned = fetch_planned_meet(get_results_db(), planned_id) if planned_id else None
            return render_page("import_upload.html", **upload_context(
                previews=[preview] if preview else [], imports=[completed_summary(saved)],
                saved_job=fetch_job_for_path(get_results_db(),current_tenant().database_slug,tenant_upload_dir()/safe_name),
                reviewing_existing=True, saved_review=True, saved_run=saved,
                selected_planned_meet_id=planned_id if planned else None, selected_planned_meet=planned,
                success_message="Saved import details. Upload a corrected file to change results." if preview else
                                "This older import has summary totals only. Detailed decisions were not saved at the time.",
            ))
        path = (tenant_upload_dir() / safe_name).resolve()
        upload_root = tenant_upload_dir().resolve()
        if safe_name != filename or not path.is_relative_to(upload_root) or not path.is_file():
            return render_page(
                "import_upload.html",
                **upload_context(errors=["That saved meet file is no longer available. Upload a new copy to continue."]),
            ), 404
        if path.suffix.lower() not in {".hy3", ".mdb"}:
            abort(404)
        with transaction(get_results_db()):
            job = enqueue_job(get_results_db(), namespace=current_tenant().database_slug, path=path,
                source_hash=file_sha256(path), parser_version=PARSER_VERSION, actor=actor_email(),
                context={"team_codes": list(current_tenant().team_codes)}, timestamp=timestamp())
        return redirect(url_for("import_jobs_page", ids=job["job_id"]))

    @app.post("/api/imports")
    @limit(api_import_rate_limit, methods=["POST"])
    def import_submit() -> Any:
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
            if filename.name != item.strip() or filename.suffix.lower() not in {".hy3", ".mdb"}:
                return jsonify({"error": "Each path must be the filename of an uploaded HY3 or MDB file."}), 400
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

        jobs = []
        with transaction(get_results_db()):
            for path in input_paths:
                job = enqueue_job(get_results_db(), namespace=current_tenant().database_slug, path=path,
                    source_hash=file_sha256(path), parser_version=PARSER_VERSION, actor=actor_email(),
                    context={"team_codes": list(current_tenant().team_codes), "auto_confirm": True}, timestamp=timestamp())
                jobs.append({"job_id": job["job_id"], "status": job["status"]})
        record_audit_event("meet_file.queued", f"Received {len(jobs)} result files.", category="data_import",
            metadata={"files": [p.name for p in input_paths], "job_ids": [j["job_id"] for j in jobs]})
        return jsonify(jobs=jobs), 202
