from __future__ import annotations

from time import perf_counter
import json
from pathlib import Path
from typing import Any

from flask import (
    make_response,
    abort,
    Flask,
    redirect,
    render_template,
    request,
    url_for,
)

from swimresults.platform.request_db import current_tenant, get_results_db
from swimresults.imports.repository import (
    find_import_by_hash,
    latest_saved_review,
    list_import_runs,
    list_import_runs_by_ids,
    list_jobs,
    fetch_job_for_path,
)
from swimresults.imports.application import completed_summary
from swimresults.meets.repository import fetch_planned_meet, list_planned_meets
from swimresults.meets.service import list_meet_choices
from swimresults.shared.time_utils import normalize_match_text


def register_import_routes(
    app: Flask,
    *,
    import_upload_dir: Path,
    max_hy3_files: int = 100,
    max_upload_bytes: int = 100 * 1024 * 1024,
    upload_bytes_per_second: int = 5 * 1024 * 1024,
) -> None:
    def render_page(template, **context):
        started = perf_counter()
        response = make_response(render_template(template, **context))
        response.headers["Server-Timing"] = (
            f"render;dur={(perf_counter() - started) * 1000:.2f}"
        )
        return response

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
            if (
                normalized_name
                and normalize_match_text(str(planned.get("name") or ""))
                == normalized_name
            ):
                return int(planned["planned_meet_id"])
        return None

    def upload_context(**extra: Any) -> dict[str, Any]:
        completed_ids = [
            int(value)
            for value in str(request.args.get("completed") or "").split(",")[
                :max_hy3_files
            ]
            if value.isdigit()
        ]
        completed_runs = list_import_runs_by_ids(get_results_db(), completed_ids)
        completed_imports = [
            completed_summary(item)
            for item in completed_runs
            if item["status"] == "completed"
        ]
        selected_planned_meet_id = request.values.get("planned_meet_id", type=int)
        selected_planned_meet = (
            fetch_planned_meet(get_results_db(), selected_planned_meet_id)
            if selected_planned_meet_id is not None
            else None
        )
        if selected_planned_meet is None:
            selected_planned_meet_id = None
        context = {
            "jobs": list_jobs(
                get_results_db(), current_tenant().database_slug, active_only=True
            ),
            "errors": [],
            "previews": [],
            "imports": completed_imports,
            "planned_meets": list_meet_choices(get_results_db()),
            "import_history": list_import_runs(get_results_db()),
            "selected_planned_meet_id": selected_planned_meet_id,
            "selected_planned_meet": selected_planned_meet,
            "create_meet": str(request.values.get("create_meet") or "").lower()
            in {"1", "true", "yes", "on"},
            "max_upload_files": max_hy3_files,
            "max_upload_bytes": max_upload_bytes,
            "max_upload_mb": max_upload_bytes // (1024 * 1024),
            "upload_rate_mbps": upload_bytes_per_second // (1024 * 1024),
            "success_message": (
                "The results were added. Review the short summary below, then continue with the meet or Team Results."
                if completed_imports
                else ""
            ),
        }
        context.update(extra)
        previews = context["previews"]
        contextual_planned_meet = context["selected_planned_meet"]
        context["multiple_previews"] = len(previews) > 1
        for preview in previews:
            preview["selected_planned_meet"] = (
                contextual_planned_meet if len(previews) == 1 else None
            )
        return context

    @app.get("/upload/")
    def import_upload():
        return render_page("import_upload.html", **upload_context())

    @app.get("/upload/jobs")
    def import_jobs_page():
        ids = [
            int(value)
            for value in request.args.get("ids", "").split(",")[:max_hy3_files]
            if value.isdigit()
        ]
        jobs = list_jobs(
            get_results_db(), current_tenant().database_slug, ids, active_only=not ids
        )
        if ids and len(jobs) != len(set(ids)):
            abort(404)
        jobs = sorted(jobs, key=lambda job: job["job_id"])
        if not jobs:
            return redirect(url_for("import_upload"))
        if all(job["status"] == "completed" for job in jobs):
            return redirect(
                url_for(
                    "import_upload",
                    completed=",".join(str(job["completed_run_id"]) for job in jobs),
                )
            )
        jobs = [job for job in jobs if job["status"] not in {"completed", "cancelled"}]
        if not jobs:
            return redirect(url_for("import_upload"))
        if all(job["status"] == "needs_review" for job in jobs):
            previews = []
            from swimresults.imports.commands import (
                identity_revision,
                submission_review,
            )

            identity_version = identity_revision(get_results_db())
            for job in jobs:
                reviewed = submission_review(
                    get_results_db(),
                    current_tenant().database_slug,
                    job["job_id"],
                    identity_version=identity_version,
                )
                preview = reviewed["review"]
                preview["submission_id"] = job["job_id"]
                preview["revision"] = reviewed["revision"]
                preview["previous_import"] = find_import_by_hash(
                    get_results_db(), job["source_hash"]
                )
                preview["suggested_planned_meet_id"] = matching_planned_meet_id(
                    get_results_db(), preview.get("meet")
                )
                if preview.get("remembered_planned_meet_id"):
                    preview["suggested_planned_meet_id"] = int(
                        preview["remembered_planned_meet_id"]
                    )
                previews.append(preview)
            context = json.loads(jobs[0]["context_json"])
            planned_id = previews[0].get("remembered_planned_meet_id") or context.get(
                "planned_meet_id"
            )
            planned = (
                fetch_planned_meet(get_results_db(), int(planned_id))
                if str(planned_id).isdigit()
                else None
            )
            return render_page(
                "import_upload.html",
                **upload_context(
                    previews=previews,
                    selected_planned_meet=planned,
                    selected_planned_meet_id=planned_id if planned else None,
                    create_meet=bool(context.get("create_meet")),
                ),
            )
        return render_page("import_jobs.html", jobs=public_import_rows(jobs))

    @app.get("/upload/review/<path:filename>")
    def import_upload_review(filename: str) -> str | tuple[str, int]:
        safe_name = Path(filename).name
        if safe_name != filename:
            return render_page(
                "import_upload.html",
                **upload_context(errors=["That saved upload could not be found."]),
            ), 404
        saved = latest_saved_review(get_results_db(), safe_name)
        if saved is not None:
            preview = json.loads(saved.get("review_json") or "{}")
            path = (tenant_upload_dir() / safe_name).resolve()
            job = fetch_job_for_path(
                get_results_db(), current_tenant().database_slug, path
            )
            if preview and job is not None:
                preview["submission_id"] = job["job_id"]
            planned_id = saved.get("planned_meet_id")
            planned = (
                fetch_planned_meet(get_results_db(), planned_id) if planned_id else None
            )
            return render_page(
                "import_upload.html",
                **upload_context(
                    previews=[preview] if preview else [],
                    imports=[completed_summary(saved)],
                    reviewing_existing=True,
                    saved_review=True,
                    saved_run=saved,
                    selected_planned_meet_id=planned_id if planned else None,
                    selected_planned_meet=planned,
                ),
            )
        path = (tenant_upload_dir() / safe_name).resolve()
        upload_root = tenant_upload_dir().resolve()
        if (
            safe_name != filename
            or not path.is_relative_to(upload_root)
            or not path.is_file()
        ):
            return render_page(
                "import_upload.html",
                **upload_context(
                    errors=[
                        "That saved meet file is no longer available. Upload a new copy to continue."
                    ]
                ),
            ), 404
        if path.suffix.lower() not in {".hy3", ".mdb"}:
            abort(404)
        job = fetch_job_for_path(get_results_db(), current_tenant().database_slug, path)
        if job is None:
            return render_page(
                "import_upload.html",
                **upload_context(
                    errors=["Upload this saved file again to start a submission."]
                ),
            ), 404
        return redirect(url_for("import_jobs_page", ids=job["job_id"]))
