from dataclasses import dataclass, field
from datetime import UTC, datetime
from hashlib import sha256
import json
from pathlib import Path
import re
import time

from swimresults.shared.commands import CommandError
from swimresults.platform.transactions import transaction
from swimresults.imports.models import PARSER_VERSION
from swimresults.imports.repository import (
    enqueue_job,
    fetch_job,
    fetch_review_job,
    review_identity_state,
    transition_job,
    submission_page,
    worker_status,
    replace_unapplied_source,
    submission_import_deleted,
    planned_meet_exists,
)
from swimresults.imports.service import file_sha256


def timestamp():
    return datetime.now(UTC).isoformat()


@dataclass(frozen=True)
class ReviewDecision:
    mode: str = ""
    planned_meet_id: int | None = None
    create_meet: bool = False
    decisions: dict[str, str] = field(default_factory=dict)

    @classmethod
    def parse(cls, payload):
        if not isinstance(payload, dict) or set(payload) - {
            "mode",
            "planned_meet_id",
            "create_meet",
            "decisions",
        }:
            raise CommandError(
                "invalid_confirmation",
                "Use mode, planned_meet_id, create_meet and decisions.",
            )
        mode = payload.get("mode", "")
        planned = payload.get("planned_meet_id")
        create = payload.get("create_meet", False)
        decisions = payload.get("decisions", {})
        if (
            not isinstance(mode, str)
            or mode not in {"", "club", "external"}
            or type(create) is not bool
        ):
            raise CommandError(
                "invalid_confirmation", "Choose a valid import mode and meet action."
            )
        if planned is not None and (type(planned) is not int or planned <= 0):
            raise CommandError(
                "invalid_confirmation",
                "planned_meet_id must be a positive integer or null.",
            )
        if planned is not None and create:
            raise CommandError(
                "invalid_confirmation", "Choose an existing meet or create one."
            )
        if (
            not isinstance(decisions, dict)
            or len(decisions) > 10000
            or any(
                not isinstance(k, str)
                or len(k) > 200
                or not isinstance(v, str)
                or not re.fullmatch(r"|ignore|create|match:[1-9][0-9]*", v)
                for k, v in decisions.items()
            )
        ):
            raise CommandError(
                "invalid_decisions",
                "Provide source identifiers mapped to valid swimmer decisions.",
            )
        return cls(mode, planned, create, decisions)


def require_submission(connection, namespace, submission_id):
    job = fetch_job(connection, namespace, submission_id)
    if job is None:
        raise CommandError("not_found", "Submission not found.", 404)
    return job


def submission_view(job):
    actions = {
        "uploaded": ["cancel"],
        "parsing": ["cancel"],
        "needs_review": ["confirm", "cancel"],
        "ready": ["cancel"],
        "importing": [],
        "completed": ["reopen", "reprocess"],
        "failed": ["retry", "cancel", "reprocess"],
        "cancelled": ["reprocess"],
    }
    return {
        "id": job["job_id"],
        "filename": Path(job["source_file"]).name,
        "status": job["status"],
        "is_approved": bool(
            job.get("is_approved")
            or job.get("decisions_json", "{}") != "{}"
            or job["status"] in {"ready", "importing", "completed"}
        ),
        "created_at": job["created_at"],
        "updated_at": job["updated_at"],
        "allowed_actions": actions[job["status"]],
        "error": {"code": "processing_failed", "message": job["error_message"]}
        if job.get("error_message")
        else None,
        "completed_run_id": job.get("completed_run_id"),
    }


def list_submissions(connection, namespace, *, after=0, limit=50, ids=()):
    rows = submission_page(connection, namespace, after=after, limit=limit + 1, ids=ids)
    return {
        "submissions": [submission_view(j) for j in rows[:limit]],
        "next_cursor": rows[limit - 1]["job_id"] if len(rows) > limit else None,
        "worker": worker_readiness(connection),
    }


def worker_readiness(connection):
    last = worker_status(connection)
    age = max(0, time.time() - last) if last is not None else None
    return {
        "available": age is not None and age < 45,
        "heartbeat_age_seconds": round(age, 1) if age is not None else None,
    }


def queue_sources(connection, namespace, paths, hashes, actor, context):
    jobs = []
    with transaction(connection):
        for path in paths:
            job = enqueue_job(
                connection,
                namespace=namespace,
                path=path,
                source_hash=hashes[path],
                parser_version=PARSER_VERSION,
                actor=actor,
                context=context,
                timestamp=timestamp(),
            )
            if job["status"] == "cancelled" or (
                job["status"] == "completed"
                and submission_import_deleted(connection, job)
            ):
                replace_unapplied_source(
                    connection, namespace, job["job_id"], path, context
                )
                transition_job(
                    connection,
                    namespace,
                    job["job_id"],
                    action="reprocess",
                    decisions={},
                    timestamp=timestamp(),
                )
                job = require_submission(connection, namespace, job["job_id"])
            jobs.append(submission_view(job))
    return {"submissions": jobs}


def identity_revision(connection):
    return sha256(
        json.dumps(review_identity_state(connection), separators=(",", ":")).encode()
    ).hexdigest()


def submission_review(connection, namespace, submission_id, *, identity_version=None):
    job = fetch_review_job(connection, namespace, submission_id)
    if job is None:
        raise CommandError("not_found", "Submission not found.", 404)
    if not job["preview_json"]:
        raise CommandError(
            "review_not_ready", "This submission is not ready to review.", 409
        )
    preview = json.loads(job["preview_json"])
    preview.pop("path", None)
    remembered = json.loads(job.get("decisions_json") or "{}")
    remembered_decisions = remembered.get("decisions") or {}
    for row in preview.get("review_rows") or []:
        saved = remembered_decisions.get(row.get("source_key"))
        if saved is None:
            continue
        row["default_decision"] = saved
        if saved.startswith("match:"):
            swimmer_id = int(saved.partition(":")[2])
            candidate = next(
                (
                    item
                    for item in row.get("candidates") or []
                    if int(item.get("swimmer_id") or 0) == swimmer_id
                ),
                None,
            )
            if candidate is not None:
                row["matched_swimmer"] = candidate
                row["match_reason"] = "saved decision"
    if remembered_decisions:
        preview["attention_rows"] = [
            row for row in preview.get("review_rows") or [] if not row.get("default_decision")
        ]
        preview["automatic_rows"] = [
            row for row in preview.get("review_rows") or [] if row.get("default_decision")
        ]
        preview["club_attention_count"] = sum(
            not row.get("is_unaffiliated") for row in preview["attention_rows"]
        )
        preview["unaffiliated_attention_count"] = sum(
            bool(row.get("is_unaffiliated")) for row in preview["attention_rows"]
        )
        preview["automatic_count"] = len(preview["automatic_rows"])
    if remembered.get("mode") in {"club", "external"}:
        preview["mode"] = remembered["mode"]
    preview["remembered_planned_meet_id"] = remembered.get("planned_meet_id")
    preview["remembered_create_meet"] = bool(remembered.get("create_meet"))
    revision = sha256(
        json.dumps(
            [
                job["updated_at"],
                job["status"],
                identity_version or identity_revision(connection),
                job["preview_json"],
            ],
            separators=(",", ":"),
        ).encode()
    ).hexdigest()
    return {"submission": submission_view(job), "revision": revision, "review": preview}


def confirm_submission(
    connection,
    namespace,
    submission_id,
    payload,
    revision,
    actor,
    *,
    identity_version=None,
):
    decision = ReviewDecision.parse(payload)
    with transaction(connection):
        job = fetch_review_job(connection, namespace, submission_id)
        if job is None:
            raise CommandError("not_found", "Submission not found.", 404)
        if job["status"] != "needs_review":
            raise CommandError(
                "invalid_transition",
                "This submission is not awaiting confirmation.",
                409,
            )
        review = submission_review(
            connection, namespace, submission_id, identity_version=identity_version
        )
        if not revision:
            raise CommandError(
                "revision_required", "Send the review revision in If-Match.", 428
            )
        if revision != review["revision"]:
            raise CommandError(
                "stale_review",
                "Swimmer or meet information changed. Reload the review before confirming.",
                412,
            )
        allowed_keys = {row["source_key"] for row in review["review"]["review_rows"]}
        if set(decision.decisions) - allowed_keys:
            raise CommandError(
                "invalid_decisions",
                "A decision refers to a swimmer outside this submission.",
            )
        if decision.planned_meet_id is not None and not planned_meet_exists(
            connection, decision.planned_meet_id
        ):
            raise CommandError(
                "planned_meet_not_found",
                "That planned meet is no longer available. Reload the review and choose another meet.",
                409,
            )
        from dataclasses import asdict

        transition_job(
            connection,
            namespace,
            submission_id,
            action="confirm",
            decisions={**asdict(decision), "reviewed_by": actor},
            timestamp=timestamp(),
        )
        return submission_view(fetch_review_job(connection, namespace, submission_id))


def confirm_submissions(connection, namespace, payload, actor):
    items = payload.get("submissions")
    if (
        set(payload) != {"submissions"}
        or not isinstance(items, list)
        or not 1 <= len(items) <= 100
    ):
        raise CommandError(
            "invalid_confirmation", "Choose between 1 and 100 files to confirm."
        )
    ids = set()
    for item in items:
        if (
            not isinstance(item, dict)
            or set(item) != {"id", "revision", "decision"}
            or type(item["id"]) is not int
            or not isinstance(item["revision"], str)
        ):
            raise CommandError(
                "invalid_confirmation", "Each file needs an ID, revision and decision."
            )
        if item["id"] in ids:
            raise CommandError(
                "invalid_confirmation", "Each file may appear only once."
            )
        ids.add(item["id"])
    with transaction(connection):
        identity_version = identity_revision(connection)
        confirmed = []
        for item in items:
            try:
                confirmed.append(
                    confirm_submission(
                        connection,
                        namespace,
                        item["id"],
                        item["decision"],
                        item["revision"],
                        actor,
                        identity_version=identity_version,
                    )
                )
            except CommandError as error:
                error.details["submission_id"] = item["id"]
                raise
        return {"submissions": confirmed}


def submission_action(connection, namespace, submission_id, action, actor):
    with transaction(connection):
        job = require_submission(connection, namespace, submission_id)
        if action not in {"retry", "cancel", "reprocess", "reopen"}:
            raise CommandError("not_found", "Unknown submission action.", 404)
        if action not in submission_view(job)["allowed_actions"]:
            raise CommandError(
                "invalid_transition",
                "This action is not available in the current state.",
                409,
            )
        if action == "reopen" and not job.get("artifact_json"):
            raise CommandError(
                "review_unavailable",
                "This older import has no retained review artifact.",
                409,
            )
        if action == "reprocess" and job["parser_version"] != PARSER_VERSION:
            path = Path(job["source_file"])
            if not path.is_file():
                raise CommandError(
                    "source_unavailable",
                    "Upload the original file to use the updated parser.",
                    409,
                )
            job = enqueue_job(
                connection,
                namespace=namespace,
                path=path,
                source_hash=file_sha256(path),
                parser_version=PARSER_VERSION,
                actor=actor,
                context={**json.loads(job["context_json"]), "auto_confirm": False},
                timestamp=timestamp(),
            )
        else:
            transition_job(
                connection,
                namespace,
                submission_id,
                action=action,
                decisions={},
                timestamp=timestamp(),
            )
            job = require_submission(connection, namespace, submission_id)
        return submission_view(job)
