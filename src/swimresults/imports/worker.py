from contextlib import closing, contextmanager
from datetime import UTC, datetime
import argparse
import fcntl
import json
from pathlib import Path
import sqlite3
import threading
import time
from uuid import uuid4

from swimresults.admin.audit.service import record_audit_event
from swimresults.platform.database import connect_results_db
from swimresults.platform.club_namespace import install_club_namespace
from swimresults.platform.transactions import transaction
from swimresults.imports.application import confirm_import, _json_value
from swimresults.imports.models import ParsedMeetBundle
from swimresults.imports.repository import (
    claim_job,
    finish_job,
    renew_job_lease,
    job_has_lease,
    worker_heartbeat,
)
from swimresults.imports.commands import ReviewDecision
from swimresults.imports.service import parse_meet_file, preview_meet_file, file_sha256


def timestamp():
    return datetime.now(UTC).isoformat()


@contextmanager
def worker_lock(db_path):
    with Path(str(Path(db_path).resolve()) + ".import-worker.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError(
                "An import worker is already running for this database."
            ) from None
        yield lock


def _heartbeat(db_path, job, stop):
    while not stop.wait(20):
        with closing(sqlite3.connect(db_path, timeout=5)) as connection, connection:
            try:
                renew_job_lease(connection, job, time.time() + 60)
                worker_heartbeat(connection, "primary", time.time())
            except sqlite3.OperationalError:
                pass


def process_next(db_path):
    db_path = Path(db_path)
    connection = connect_results_db(db_path)
    try:
        with transaction(connection):
            worker_heartbeat(connection, "primary", time.time())
            job = claim_job(
                connection, token=uuid4().hex, now=time.time(), timestamp=timestamp()
            )
        if job is None:
            return False
        audit_actor = job["created_by"]
        audit_request_id = None
        outcome = None
        run_id = None
        stop = threading.Event()
        heartbeat = threading.Thread(
            target=_heartbeat, args=(db_path, job, stop), daemon=True
        )
        heartbeat.start()
        try:
            install_club_namespace(
                connection,
                job["club_namespace"],
                include_results_tables=True,
                include_hy3_tables=True,
            )
            context = json.loads(job["context_json"])
            audit_request_id = context.get("request_id")
            path = Path(job["source_file"])
            timings = {**context.get("timings", {}), **json.loads(job["timings_json"])}
            started = time.perf_counter()
            if job["status"] == "parsing":
                if job["artifact_json"]:
                    bundle = ParsedMeetBundle.loads(job["artifact_json"])
                    timings["artifact_decode_ms"] = round(
                        (time.perf_counter() - started) * 1000, 2
                    )
                else:
                    if file_sha256(path) != job["source_hash"]:
                        raise ValueError("The saved file changed. Upload it again.")
                    timings["verify_hash_ms"] = round(
                        (time.perf_counter() - started) * 1000, 2
                    )
                    started = time.perf_counter()
                    bundle = ParsedMeetBundle(*parse_meet_file(path))
                    timings["parse_ms"] = round(
                        (time.perf_counter() - started) * 1000, 2
                    )
                started = time.perf_counter()
                preview = preview_meet_file(
                    path,
                    connection,
                    allowed_team_codes=set(context["team_codes"]),
                    parsed=bundle.unpack(),
                    source_hash=job["source_hash"],
                )
                timings["matching_ms"] = round(
                    (time.perf_counter() - started) * 1000, 2
                )
                preview.pop("path", None)
                started = time.perf_counter()
                artifact = bundle.dumps()
                review = json.dumps(preview, default=_json_value)
                timings["artifact_encode_ms"] = round(
                    (time.perf_counter() - started) * 1000, 2
                )
                review_status = "ready" if context.get("auto_confirm") else "needs_review"
                with transaction(connection):
                    finish_job(
                        connection,
                        job,
                        status=review_status,
                        timestamp=timestamp(),
                        artifact=artifact,
                        preview=review,
                        timings=timings,
                    )
                if review_status == "needs_review":
                    outcome = "needs_review"
            else:
                bundle = ParsedMeetBundle.loads(job["artifact_json"])
                wait_started = time.perf_counter()
                with transaction(connection):
                    timings["db_wait_ms"] = round(
                        (time.perf_counter() - wait_started) * 1000, 2
                    )
                    started = time.perf_counter()
                    decisions = json.loads(job["decisions_json"])
                    audit_actor = decisions.get("reviewed_by", job["created_by"])
                    run_id, _ = confirm_import(
                        connection,
                        path,
                        team_codes=set(context["team_codes"]),
                        decision=ReviewDecision.parse(
                            {k: v for k, v in decisions.items() if k != "reviewed_by"}
                        ),
                        actor=audit_actor,
                        parsed=bundle.unpack(),
                        source_hash=job["source_hash"],
                        initial_timings=timings,
                    )
                    timings["apply_ms"] = round(
                        (time.perf_counter() - started) * 1000, 2
                    )
                    finish_job(
                        connection,
                        job,
                        status="completed",
                        timestamp=timestamp(),
                        run_id=run_id,
                        timings=timings,
                    )
                outcome = "completed"
        except (
            ValueError,
            OSError,
            sqlite3.Error,
            KeyError,
            TypeError,
            RuntimeError,
        ) as error:
            import logging

            logging.getLogger(__name__).error(
                "Submission %s failed: %s request_id=%s",
                job["job_id"],
                type(error).__name__,
                audit_request_id or "",
            )
            with transaction(connection):
                # Cancellation wins over any late parser result.
                if job_has_lease(connection, job):
                    finish_job(
                        connection,
                        job,
                        status="failed",
                        timestamp=timestamp(),
                        error="We could not finish this file. No partial results were saved. Try again or upload a fresh copy.",
                    )
                    outcome = "failed"
        finally:
            stop.set()
            heartbeat.join()
        if outcome:
            description, outcome_label = {
                "needs_review": ("Meet result file is ready for review.", "Needs review"),
                "completed": ("Meet result import completed.", "Completed"),
                "failed": ("Meet result import failed.", "Failed"),
            }[outcome]
            record_audit_event(
                f"meet_file.{outcome}", description,
                category="data_import", level="error" if outcome == "failed" else "info",
                club_slug=job["club_slug"] or job["club_namespace"],
                actor_type="system", actor_email=audit_actor, request_id=audit_request_id,
                db_path=db_path, metadata={"submission_id": job["job_id"], "run_id": run_id if outcome == "completed" else None, "outcome": outcome_label},
            )
        return True
    finally:
        connection.close()


def main():
    parser = argparse.ArgumentParser(
        description="Process saved swim result files, one at a time."
    )
    parser.add_argument("--db", default="results/swimresults.sqlite")
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    with worker_lock(args.db):
        while True:
            worked = process_next(args.db)
            if args.once:
                return 0
            if not worked:
                time.sleep(2)


if __name__ == "__main__":
    raise SystemExit(main())
