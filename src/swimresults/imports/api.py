from pathlib import Path
from time import perf_counter
from swimresults.admin.audit.service import record_audit_event

from flask import current_app, g, request, session, url_for

from swimresults.api.commands import execute_once
from swimresults.api.http import success, json_command, idempotency_key
from swimresults.api.serialization import public_value
from swimresults.platform.request_db import current_tenant, get_results_db
from swimresults.api.access import AccessContext
from swimresults.shared.commands import CommandError
from swimresults.shared.web_security import is_valid_csrf_request
from swimresults.imports.commands import (
    queue_sources,
    list_submissions,
    submission_view,
    submission_review,
    confirm_submission,
    confirm_submissions,
    submission_action,
    worker_readiness,
)
from swimresults.imports.service import file_sha256
from swimresults.imports.upload import save_uploaded_meet_files
from swimresults.imports.repository import fetch_job, list_jobs


BASE = "/api/v1/meet-results/submissions"


def register_submission_api(
    app,
    *,
    upload_dir,
    max_files,
    max_bytes,
    stored_file_limit,
    storage_bytes,
    csrf_enabled,
    limiter,
    upload_rate_limit,
):
    def access():
        scope = AccessContext.from_request()
        if "imports.manage" not in scope.capabilities:
            raise CommandError(
                "forbidden", "Your account cannot manage meet results.", 403
            )
        return scope

    def actor():
        return str(
            session.get("coach_email") or session.get("admin_email") or "unknown"
        )

    def once(command, key, payload, execute, *, action, description):
        scope = access()
        result = execute_once(
            get_results_db(),
            club_id=scope.club_id,
            principal=f"{scope.role}:{scope.principal_id}",
            command=command,
            key=key,
            payload=payload,
            execute=execute,
            after_commit=lambda result: record_audit_event(
                action, description, category="data_import", status_code=202,
                metadata={
                    "submission_ids": [item["id"] for item in result.get("submissions", [result])],
                    "outcome": "Accepted",
                },
            ),
        )
        from swimresults.imports.runtime import wake_processing

        wake_processing(current_app.config["RESULTS_DB_PATH"])
        return result

    @app.post(BASE)
    def submission_create():
        access()
        key = idempotency_key()
        if not is_valid_csrf_request(enabled=csrf_enabled):
            raise CommandError(
                "csrf_invalid", "Refresh the upload page and try again.", 403
            )
        if request.mimetype != "multipart/form-data":
            raise CommandError(
                "unsupported_media_type", "Upload files using multipart/form-data.", 415
            )
        if not any(item.filename for item in request.files.getlist("files")):
            raise CommandError(
                "invalid_upload", "Select at least one meet result file."
            )
        raw_meet = request.form.get("planned_meet_id", "")
        if raw_meet and (
            not raw_meet.isdigit() or not 1 <= int(raw_meet) <= 2147483647
        ):
            raise CommandError("invalid_meet", "Choose a valid planned meet.")
        namespace = current_tenant().database_slug
        paths = []
        committed = False
        try:
            started = perf_counter()
            paths = save_uploaded_meet_files(
                Path(upload_dir) / namespace,
                request.files.getlist("files"),
                max_files=max_files,
                max_batch_bytes=max_bytes,
                stored_file_limit=stored_file_limit,
                storage_limit_bytes=storage_bytes,
            )
            storage_ms = round((perf_counter() - started) * 1000, 2)
            started = perf_counter()
            hashes = {path: file_sha256(path) for path in paths}
            hash_ms = round((perf_counter() - started) * 1000, 2)
            context = {
                "team_codes": list(current_tenant().team_codes),
                "planned_meet_id": int(raw_meet) if raw_meet else None,
                "create_meet": request.form.get("create_meet") == "1",
            }
            data = once(
                "meet-results.submit",
                key,
                {"hashes": sorted(hashes.values()), "context": context},
                lambda: queue_sources(
                    get_results_db(),
                    namespace,
                    paths,
                    hashes,
                    actor(),
                    {
                        **context,
                        "request_id": g.api_request_id,
                        "timings": {
                            "batch_storage_extract_ms": storage_ms,
                            "hash_ms": hash_ms,
                        },
                    },
                ),
                action="meet_file.queued", description="Meet result submission accepted.",
            )
            committed = True
        except ValueError as error:
            if isinstance(error, CommandError):
                raise
            raise CommandError("invalid_upload", str(error)) from error
        except OSError as error:
            raise CommandError(
                "storage_unavailable",
                "The upload could not be stored. Please try again.",
                503,
            ) from error
        finally:
            if not committed:
                for path in paths:
                    path.unlink(missing_ok=True)
        retained = {
            fetch_job(get_results_db(), namespace, item["id"])["source_file"]
            for item in data["submissions"]
        }
        for path in paths:
            if str(path.resolve()) not in retained:
                path.unlink(missing_ok=True)
        data = {
            **data,
            "location": url_for(
                "import_jobs_page",
                ids=",".join(str(item["id"]) for item in data["submissions"]),
            ),
            "worker": worker_readiness(get_results_db()),
        }
        response, status = success(data, 202)
        response.headers["Location"] = url_for(
            "submission_get", submission_id=data["submissions"][0]["id"]
        )
        return response, status

    if limiter:
        limiter.limit(upload_rate_limit, methods=["POST"])(submission_create)

    @app.get(BASE)
    def submission_list():
        access()
        try:
            after = int(request.args.get("cursor", "0"))
            limit = int(request.args.get("limit", "50"))
            ids = tuple(int(value) for value in request.args.getlist("id"))
        except ValueError:
            raise CommandError(
                "invalid_pagination", "Use numeric IDs, cursor and limit."
            ) from None
        if (
            not 0 <= after <= 2147483647
            or not 1 <= limit <= 100
            or len(ids) > 100
            or any(not 1 <= i <= 2147483647 for i in ids)
        ):
            raise CommandError(
                "invalid_pagination", "Use positive IDs and a limit between 1 and 100."
            )
        return success(
            list_submissions(
                get_results_db(),
                current_tenant().database_slug,
                after=after,
                limit=limit,
                ids=ids,
            )
        )

    @app.get(BASE + "/<int:submission_id>")
    def submission_get(submission_id):
        access()
        rows = list_jobs(
            get_results_db(), current_tenant().database_slug, [submission_id]
        )
        if not rows:
            raise CommandError("not_found", "Submission not found.", 404)
        return success(submission_view(rows[0]))

    @app.get(BASE + "/<int:submission_id>/review")
    def submission_review_get(submission_id):
        access()
        data = submission_review(
            get_results_db(), current_tenant().database_slug, submission_id
        )
        response, status = success(public_value(data))
        response.set_etag(data["revision"])
        return response, status

    @app.post(BASE + "/<int:submission_id>/confirm")
    def submission_confirm(submission_id):
        access()
        payload = json_command(csrf_enabled=csrf_enabled)
        key = idempotency_key()
        revision = request.headers.get("If-Match", "").strip('"')
        data = once(
            f"meet-results.confirm:{submission_id}",
            key,
            {"command": payload, "revision": revision},
            lambda: confirm_submission(
                get_results_db(),
                current_tenant().database_slug,
                submission_id,
                payload,
                revision,
                actor(),
            ),
            action="meet_file.confirmed", description="Meet result import confirmed.",
        )
        return success(data, 202)

    @app.post(BASE + "/confirm")
    def submissions_confirm():
        access()
        payload = json_command(csrf_enabled=csrf_enabled)
        data = once(
            "meet-results.confirm-batch",
            idempotency_key(),
            payload,
            lambda: confirm_submissions(
                get_results_db(), current_tenant().database_slug, payload, actor()
            ),
            action="meet_file.confirmed", description="Meet result imports confirmed.",
        )
        return success(data, 202)

    @app.post(BASE + "/<int:submission_id>/<action>")
    def submission_action_post(submission_id, action):
        access()
        payload = json_command(csrf_enabled=csrf_enabled)
        if payload:
            raise CommandError(
                "invalid_command", "Send an empty object for this action."
            )
        key = idempotency_key()
        data = once(
            f"meet-results.{action}:{submission_id}",
            key,
            payload,
            lambda: submission_action(
                get_results_db(),
                current_tenant().database_slug,
                submission_id,
                action,
                actor(),
            ),
            action=f"meet_file.{action}", description="Meet result submission action accepted.",
        )
        return success(data, 202)
