from __future__ import annotations

import sqlite3
from typing import Callable, Iterable
from swimresults.imports.models import ParsedMeet, ParsedAthlete, ParsedResult
from swimresults.imports.normalization import (
    ROUND_LETTER_TO_NAME,
    STROKE_LETTER_TO_INT,
    build_event_id,
    build_event_name,
    build_meet_id,
    build_member_key,
    derive_season_id,
    format_time_text,
    normalize_team_code,
    swimmer_display_name,
)
from swimresults.shared.time_utils import event_age_bounds
import json
from typing import Any


def fetch_identity_alias(
    connection: sqlite3.Connection, source_kind: str, source_key: str
) -> dict[str, Any] | None:
    row = connection.execute(
        """
        SELECT * FROM swimmer_identity_aliases
        WHERE source_kind = ? AND source_key = ?
        """,
        (source_kind, source_key),
    ).fetchone()
    return dict(row) if row else None


def save_identity_alias(
    connection: sqlite3.Connection,
    *,
    source_kind: str,
    source_key: str,
    decision: str,
    swimmer_id: int | None,
    source_name: str,
    source_gender: str,
    source_birth_date: str | None,
    source_team_code: str,
    created_at: str,
    created_by: str,
) -> None:
    existing = connection.execute(
        "SELECT alias_id FROM swimmer_identity_aliases WHERE source_kind = ? AND source_key = ?",
        (source_kind, source_key),
    ).fetchone()
    values = (
        decision,
        swimmer_id,
        source_name,
        source_gender,
        source_birth_date,
        source_team_code,
        created_at,
        created_by,
    )
    if existing is not None:
        connection.execute(
            """
            UPDATE swimmer_identity_aliases
            SET decision = ?, swimmer_id = ?, source_name = ?, source_gender = ?,
                source_birth_date = ?, source_team_code = ?, created_at = ?, created_by = ?
            WHERE alias_id = ?
            """,
            (*values, int(existing["alias_id"])),
        )
    else:
        connection.execute(
            """
            INSERT INTO swimmer_identity_aliases (
                source_kind, source_key, decision, swimmer_id, source_name, source_gender,
                source_birth_date, source_team_code, created_at, created_by
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (source_kind, source_key, *values),
        )


def list_identity_swimmers(connection: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = connection.execute(
        """
        SELECT
            s.swimmer_id, s.name, s.gender, s.swimmer_age, s.usaswimming_id,
            p.first_name, p.last_name, p.preferred_name, p.birth_date
        FROM swimmers s
        LEFT JOIN swimmer_identity_profiles p ON p.swimmer_id = s.swimmer_id
        WHERE s.last_error IS NULL
          AND NOT EXISTS (
              SELECT 1
              FROM team_roster_members archive_member
              JOIN team_rosters archive_roster
                ON archive_roster.team_roster_id = archive_member.team_roster_id
              WHERE archive_roster.roster_kind = 'archive'
                AND archive_member.swimmer_id = s.swimmer_id
          )
        ORDER BY s.name COLLATE NOCASE
        """,
    ).fetchall()
    return [dict(row) for row in rows]


def upsert_identity_profile(
    connection: sqlite3.Connection,
    swimmer_id: int,
    *,
    first_name: str,
    last_name: str,
    preferred_name: str,
    birth_date: str | None,
    updated_at: str,
) -> None:
    existing = connection.execute(
        "SELECT swimmer_id, first_name, last_name, preferred_name, birth_date FROM swimmer_identity_profiles WHERE swimmer_id = ?",
        (swimmer_id,),
    ).fetchone()
    if existing is None:
        connection.execute(
            """
            INSERT INTO swimmer_identity_profiles (
                swimmer_id, first_name, last_name, preferred_name, birth_date, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (swimmer_id, first_name, last_name, preferred_name, birth_date, updated_at),
        )
    else:
        connection.execute(
            """
            UPDATE swimmer_identity_profiles
            SET first_name = ?, last_name = ?, preferred_name = ?, birth_date = ?, updated_at = ?
            WHERE swimmer_id = ?
            """,
            (
                first_name or existing["first_name"],
                last_name or existing["last_name"],
                preferred_name or existing["preferred_name"],
                birth_date or existing["birth_date"],
                updated_at,
                swimmer_id,
            ),
        )


def create_import_run(connection: sqlite3.Connection, values: dict[str, Any]) -> int:
    connection.execute(
        """
        INSERT INTO import_runs (
            source_kind, source_file, source_hash, meet_name, meet_start_date, mode, status,
            planned_meet_id, swimmer_rows, matched_rows, created_profiles, excluded_rows,
            results_written, error_message, created_at, created_by, completed_at, review_json, timings_json
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            values["source_kind"],
            values["source_file"],
            values["source_hash"],
            values.get("meet_name"),
            values.get("meet_start_date"),
            values["mode"],
            values["status"],
            values.get("planned_meet_id"),
            values.get("swimmer_rows", 0),
            values.get("matched_rows", 0),
            values.get("created_profiles", 0),
            values.get("excluded_rows", 0),
            values.get("results_written", 0),
            values.get("error_message"),
            values["created_at"],
            values["created_by"],
            values.get("completed_at"),
            json.dumps(values.get("review", {})),
            json.dumps(values.get("timings", {})),
        ),
    )
    row = connection.execute(
        """
        SELECT import_run_id FROM import_runs
        WHERE source_file = ? AND created_at = ?
        ORDER BY import_run_id DESC LIMIT 1
        """,
        (values["source_file"], values["created_at"]),
    ).fetchone()
    if row is None:
        raise RuntimeError("The import was recorded but could not be reopened.")
    return int(row["import_run_id"])


def list_import_runs(
    connection: sqlite3.Connection, *, limit: int = 50
) -> list[dict[str, Any]]:
    rows = connection.execute(
        """
        SELECT r.import_run_id, r.created_at, r.meet_name, r.source_file,
               r.results_written, r.status, m.name AS planned_meet_name
        FROM import_runs r
        LEFT JOIN planned_meets m ON m.planned_meet_id = r.planned_meet_id
        ORDER BY r.created_at DESC
        LIMIT ?
        """,
        (limit,),
    ).fetchall()
    return [dict(row) for row in rows]


def list_import_runs_for_planned_meet(
    connection: sqlite3.Connection,
    planned_meet_id: int,
) -> list[dict[str, Any]]:
    rows = connection.execute(
        """
        SELECT *
        FROM import_runs
        WHERE planned_meet_id = ? AND status = 'completed'
        ORDER BY created_at DESC, import_run_id DESC
        """,
        (planned_meet_id,),
    ).fetchall()
    return [dict(row) for row in rows]


def list_import_runs_by_ids(
    connection: sqlite3.Connection, import_run_ids: list[int]
) -> list[dict[str, Any]]:
    if not import_run_ids:
        return []
    placeholders = ", ".join("?" for _ in import_run_ids)
    rows = connection.execute(
        f"SELECT * FROM import_runs WHERE import_run_id IN ({placeholders}) ORDER BY import_run_id",
        import_run_ids,
    ).fetchall()
    return [dict(row) for row in rows]


def find_import_by_hash(
    connection: sqlite3.Connection, source_hash: str
) -> dict[str, Any] | None:
    row = connection.execute(
        """
        SELECT import_run_id, status, created_at FROM import_runs
        WHERE source_hash = ? AND status = 'completed'
        ORDER BY created_at DESC LIMIT 1
        """,
        (source_hash,),
    ).fetchone()
    return dict(row) if row else None


def latest_saved_review(
    connection: sqlite3.Connection, filename: str
) -> dict[str, Any] | None:
    row = connection.execute(
        "SELECT * FROM import_runs WHERE source_file = ? AND status IN ('completed', 'deleted') ORDER BY import_run_id DESC LIMIT 1",
        (filename,),
    ).fetchone()
    return dict(row) if row else None


def planned_meet_exists(
    connection: sqlite3.Connection, planned_meet_id: int
) -> bool:
    return connection.execute(
        "SELECT 1 FROM planned_meets WHERE planned_meet_id = ?",
        (planned_meet_id,),
    ).fetchone() is not None


def retain_result_evidence(
    connection: sqlite3.Connection, source_file: str, meet_id: int
) -> None:
    connection.execute(
        "DELETE FROM import_result_evidence WHERE source_file = ? AND meet_id = ?",
        (source_file, meet_id),
    )
    cursor = connection.execute(
        "SELECT * FROM results WHERE source_url = ? AND meet_id = ?",
        (source_file, meet_id),
    )
    columns = [column[0] for column in cursor.description]
    for row in cursor.fetchall():
        values = dict(zip(columns, row))
        key = json.dumps(
            [
                values[k]
                for k in (
                    "swimmer_id",
                    "meet_id",
                    "event_id",
                    "round_name",
                    "time_text",
                )
            ]
        )
        connection.execute(
            "INSERT OR REPLACE INTO import_result_evidence (source_file, result_key, meet_id, swimmer_id, row_json) VALUES (?, ?, ?, ?, ?)",
            (source_file, key, meet_id, values["swimmer_id"], json.dumps(values)),
        )


def backfill_result_evidence(connection: sqlite3.Connection) -> None:
    columns_available = {
        str(row[1]) for row in connection.execute("PRAGMA temp.table_info(results)")
    }
    where = (
        "origin = 'official' AND source_url IS NOT NULL"
        if "origin" in columns_available
        else "source_url IS NOT NULL"
    )
    cursor = connection.execute(
        f"SELECT * FROM results WHERE {where}"
    )
    columns = [column[0] for column in cursor.description]
    for row in cursor.fetchall():
        values = dict(zip(columns, row))
        key = json.dumps(
            [
                values[k]
                for k in (
                    "swimmer_id",
                    "meet_id",
                    "event_id",
                    "round_name",
                    "time_text",
                )
            ]
        )
        connection.execute(
            "INSERT OR IGNORE INTO import_result_evidence (source_file, result_key, meet_id, swimmer_id, row_json) VALUES (?, ?, ?, ?, ?)",
            (
                values["source_url"],
                key,
                values["meet_id"],
                values["swimmer_id"],
                json.dumps(values),
            ),
        )


def enqueue_job(
    connection,
    *,
    namespace,
    path,
    source_hash,
    parser_version,
    actor,
    context,
    timestamp,
):
    connection.execute(
        """INSERT OR IGNORE INTO main.import_jobs
        (club_namespace, source_file, source_hash, parser_version, status, created_by, created_at, updated_at, context_json)
        VALUES (?, ?, ?, ?, 'uploaded', ?, ?, ?, ?)""",
        (
            namespace,
            str(path.resolve()),
            source_hash,
            parser_version,
            actor,
            timestamp,
            timestamp,
            json.dumps(context),
        ),
    )
    return dict(
        connection.execute(
            "SELECT * FROM main.import_jobs WHERE club_namespace=? AND source_hash=? AND parser_version=?",
            (namespace, source_hash, parser_version),
        ).fetchone()
    )


def fetch_job(connection, namespace, job_id):
    row = connection.execute(
        "SELECT * FROM main.import_jobs WHERE club_namespace=? AND job_id=?",
        (namespace, job_id),
    ).fetchone()
    return dict(row) if row else None


def fetch_review_job(connection, namespace, job_id):
    row = connection.execute(
        "SELECT job_id,source_file,status,created_at,updated_at,completed_run_id,error_message,preview_json,decisions_json,decisions_json!='{}' AS is_approved FROM main.import_jobs WHERE club_namespace=? AND job_id=?",
        (namespace, job_id),
    ).fetchone()
    return dict(row) if row else None


def review_identity_state(connection):
    profiles = [
        tuple(row)
        for row in connection.execute(
            "SELECT swimmer_id,name,gender,usaswimming_id,last_error FROM swimmers ORDER BY swimmer_id"
        )
    ]
    identities = [
        tuple(row)
        for row in connection.execute(
            "SELECT * FROM swimmer_identity_profiles ORDER BY swimmer_id"
        )
    ]
    aliases = [
        tuple(row)
        for row in connection.execute(
            "SELECT * FROM swimmer_identity_aliases ORDER BY alias_id"
        )
    ]
    archived = [
        tuple(row)
        for row in connection.execute(
            "SELECT m.swimmer_id FROM team_roster_members m JOIN team_rosters r ON r.team_roster_id=m.team_roster_id WHERE r.roster_kind='archive' ORDER BY m.swimmer_id"
        )
    ]
    return profiles, identities, aliases, archived


def list_jobs(connection, namespace, job_ids=(), *, active_only=False):
    clause = (
        " AND job_id IN (" + ",".join("?" for _ in job_ids) + ")" if job_ids else ""
    )
    if active_only:
        clause += " AND status NOT IN ('completed','cancelled')"
    return [
        dict(row)
        for row in connection.execute(
            """SELECT job_id, source_file, status, created_at, updated_at,
        completed_run_id, error_message, context_json, source_hash, decisions_json!='{}' AS is_approved FROM main.import_jobs WHERE club_namespace=?"""
            + clause
            + " ORDER BY job_id DESC LIMIT 100",
            (namespace, *job_ids),
        )
    ]


def claim_job(connection, *, token, now, timestamp):
    row = connection.execute(
        """SELECT j.*, c.slug AS club_slug FROM main.import_jobs j
        LEFT JOIN main.clubs c ON c.namespace_slug=j.club_namespace
        WHERE j.status IN ('uploaded','ready')
        OR (j.status IN ('parsing','importing') AND j.lease_until < ?) ORDER BY j.job_id LIMIT 1""",
        (now,),
    ).fetchone()
    if row is None:
        return None
    job = dict(row)
    status = "parsing" if job["status"] in ("uploaded", "parsing") else "importing"
    connection.execute(
        "UPDATE main.import_jobs SET status=?, lease_token=?, lease_until=?, updated_at=? WHERE job_id=?",
        (status, token, now + 60, timestamp, job["job_id"]),
    )
    connection.execute(
        "UPDATE main.import_attempts SET finished_at=?,outcome='lease_expired' WHERE job_id=? AND finished_at IS NULL",
        (timestamp, job["job_id"]),
    )
    connection.execute(
        "INSERT INTO main.import_attempts(job_id,lease_token,stage,started_at) VALUES (?,?,?,?)",
        (job["job_id"], token, status, timestamp),
    )
    job.update(status=status, lease_token=token)
    return job


def finish_job(
    connection,
    job,
    *,
    status,
    timestamp,
    artifact=None,
    preview=None,
    timings=None,
    run_id=None,
    error=None,
):
    cursor = connection.execute(
        """UPDATE main.import_jobs SET status=?, updated_at=?, lease_token=NULL, lease_until=NULL,
        artifact_json=COALESCE(?, artifact_json), preview_json=COALESCE(?, preview_json),
        timings_json=COALESCE(?, timings_json), completed_run_id=COALESCE(?, completed_run_id), error_message=?
        WHERE job_id=? AND lease_token=? AND status=?""",
        (
            status,
            timestamp,
            artifact,
            preview,
            json.dumps(timings) if timings is not None else None,
            run_id,
            error,
            job["job_id"],
            job["lease_token"],
            job["status"],
        ),
    )
    if cursor.rowcount != 1:
        raise ValueError("This file was cancelled or its work was reclaimed.")
    connection.execute(
        "UPDATE main.import_attempts SET finished_at=?,outcome=?,error_code=? WHERE lease_token=?",
        (timestamp, status, "processing_failed" if error else None, job["lease_token"]),
    )


def transition_job(connection, namespace, job_id, *, action, decisions, timestamp):
    row = connection.execute(
        "SELECT status, length(artifact_json) AS artifact_json, decisions_json, context_json FROM main.import_jobs WHERE club_namespace=? AND job_id=?",
        (namespace, job_id),
    ).fetchone()
    job = dict(row) if row else None
    if not job:
        raise LookupError("File not found.")
    transitions = {
        "reprocess": ({"completed", "failed", "cancelled"}, "uploaded"),
        "reopen": ({"completed"}, "needs_review"),
        "confirm": ({"needs_review"}, "ready"),
        "retry": (
            {"failed"},
            "ready"
            if job["artifact_json"] and job["decisions_json"] != "{}"
            else "uploaded",
        ),
        "cancel": (
            {"uploaded", "parsing", "needs_review", "ready", "failed"},
            "cancelled",
        ),
    }
    allowed, target = transitions[action]
    if job["status"] not in allowed:
        raise ValueError(
            "This file has already moved to another step. Refresh its status."
        )
    if action == "cancel":
        connection.execute(
            "UPDATE main.import_attempts SET finished_at=?,outcome='cancelled' WHERE job_id=? AND finished_at IS NULL",
            (timestamp, job_id),
        )
    if action in {"reprocess", "reopen"}:
        context = json.loads(job["context_json"])
        context["auto_confirm"] = False
        connection.execute(
            "UPDATE main.import_jobs SET context_json=? WHERE job_id=?",
            (json.dumps(context), job_id),
        )
    connection.execute(
        """UPDATE main.import_jobs SET status=?, decisions_json=?, updated_at=?, error_message=NULL,
        lease_token=NULL, lease_until=NULL WHERE club_namespace=? AND job_id=?""",
        (
            target,
            json.dumps(decisions)
            if action in {"confirm", "reprocess"}
            else job["decisions_json"],
            timestamp,
            namespace,
            job_id,
        ),
    )


def upsert_swimmer_profile(
    roster_connection: sqlite3.Connection,
    swimmer: ParsedAthlete,
    *,
    imported_at: str,
) -> int | None:
    # Create or update a row in the `swimmers` roster, keyed by USA Swimming ID.
    # Returns the swimmer_id of the upserted row, or None when the swimmer has
    # no USA Swimming ID (those should be filtered out by the caller).
    if not swimmer.usaswimming_id:
        return None

    display_name = (
        swimmer_display_name(swimmer)
        or f"{swimmer.first_name} {swimmer.last_name}".strip()
    )
    if not display_name:
        return None

    existing = roster_connection.execute(
        "SELECT swimmer_id FROM swimmers WHERE usaswimming_id = ?",
        (swimmer.usaswimming_id,),
    ).fetchone()

    if existing is not None:
        swimmer_id = int(existing["swimmer_id"])
        try:
            archived = roster_connection.execute(
                """
                SELECT 1
                FROM team_roster_members member
                JOIN team_rosters roster ON roster.team_roster_id = member.team_roster_id
                WHERE roster.roster_kind = 'archive' AND member.swimmer_id = ?
                LIMIT 1
                """,
                (swimmer_id,),
            ).fetchone()
        except sqlite3.OperationalError:
            archived = None
        if archived is not None:
            return None
        roster_connection.execute(
            """
            UPDATE swimmers
            SET name = ?,
                gender = ?,
                imported_age = COALESCE(?, imported_age),
                last_seen_at = ?,
                last_synced_at = ?,
                last_error = NULL
            WHERE swimmer_id = ?
            """,
            (
                display_name,
                swimmer.gender,
                swimmer.age if swimmer.age is not None and swimmer.age >= 0 else None,
                imported_at,
                imported_at,
                swimmer_id,
            ),
        )
        return swimmer_id

    roster_connection.execute(
        """
        INSERT INTO swimmers (
            name, gender, hometown, swimmer_age,
            roster_page, roster_url, swimmer_url,
            last_seen_at, last_synced_at, last_error, usaswimming_id
        ) VALUES (?, ?, NULL, ?, 0, ?, ?, ?, ?, NULL, ?)
        """,
        (
            display_name,
            swimmer.gender,
            swimmer.age,
            f"hy3://{swimmer.usaswimming_id}",
            f"hy3://{swimmer.usaswimming_id}",
            imported_at,
            imported_at,
            swimmer.usaswimming_id,
        ),
    )
    # The `swimmers` view in multi-tenant mode routes INSERTs through an
    # INSTEAD OF trigger, so cursor.lastrowid is not reliable. Look the row
    # back up by the unique key we just wrote.
    row = roster_connection.execute(
        "SELECT swimmer_id FROM swimmers WHERE usaswimming_id = ?",
        (swimmer.usaswimming_id,),
    ).fetchone()
    if row is None:
        return None
    swimmer_id = int(row["swimmer_id"])
    return swimmer_id


def replace_source_swimmers(
    connection: sqlite3.Connection,
    *,
    source_file: str,
    swimmers: Iterable[ParsedAthlete],
    imported_at: str,
    roster_connection: sqlite3.Connection | None = None,
    allowed_team_codes: Iterable[str] | None = None,
    include_all_teams: bool = False,
    identity_resolver_fn: Callable[
        [sqlite3.Connection, ParsedAthlete], tuple[int | None, str]
    ]
    | None = None,
    resolution_counts: dict[str, int] | None = None,
) -> int:
    swimmer_rows = list(swimmers)
    allowed_codes = {
        normalize_team_code(code)
        for code in (
            ()
            if include_all_teams
            else (
                allowed_team_codes
                if allowed_team_codes is not None
                else configured_team_codes(connection)
            )
        )
        if normalize_team_code(code)
    }
    connection.execute(
        "DELETE FROM identity_evidence WHERE source_file = ?", (source_file,)
    )
    member_rows: dict[str, tuple[object, ...]] = {}
    swimmer_record_rows: list[tuple[object, ...]] = []
    roster = roster_connection or connection
    for swimmer in swimmer_rows:
        swimmer_team_code = normalize_team_code(swimmer.team_code)
        if allowed_codes and swimmer_team_code not in allowed_codes:
            continue
        if identity_resolver_fn is not None:
            club_swimmer_id, resolution_status = identity_resolver_fn(roster, swimmer)
            if resolution_counts is not None:
                resolution_counts[resolution_status] = (
                    resolution_counts.get(resolution_status, 0) + 1
                )
        else:
            if not swimmer.usaswimming_id:
                continue
            club_swimmer_id = upsert_swimmer_profile(
                roster, swimmer, imported_at=imported_at
            )
        member_key = build_member_key(swimmer, club_swimmer_id=club_swimmer_id)
        member_rows[member_key] = (
            member_key,
            swimmer.usaswimming_id,
            club_swimmer_id,
            swimmer_display_name(swimmer),
            swimmer.gender,
            swimmer.last_name,
            swimmer.first_name,
            swimmer.preferred_name,
            swimmer.middle_initial,
            swimmer.dob,
            swimmer.age,
            swimmer.team_code,
            imported_at,
        )
        swimmer_record_rows.append(
            (
                source_file,
                swimmer.line_number,
                member_key,
                swimmer.usaswimming_id,
                club_swimmer_id,
                swimmer.source_member_number,
                swimmer.gender,
                swimmer.last_name,
                swimmer.first_name,
                swimmer.preferred_name,
                swimmer.middle_initial,
                swimmer.age,
                swimmer.dob,
                swimmer.team_code,
                swimmer.raw_record,
                imported_at,
            )
        )

    for row in member_rows.values():
        (
            member_key,
            usaswimming_id,
            club_swimmer_id,
            athlete_name,
            gender,
            last_name,
            first_name,
            preferred_name,
            middle_initial,
            dob,
            latest_age,
            latest_team_code,
            last_imported_at,
        ) = row

        existing = connection.execute(
            "SELECT 1 FROM import_identities WHERE member_key = ?",
            (member_key,),
        ).fetchone()
        if existing:
            connection.execute(
                """
                UPDATE import_identities
                SET
                    usaswimming_id = COALESCE(?, usaswimming_id),
                    club_swimmer_id = COALESCE(?, club_swimmer_id),
                    athlete_name = COALESCE(?, athlete_name),
                    gender = ?,
                    last_name = ?,
                    first_name = ?,
                    preferred_name = ?,
                    middle_initial = ?,
                    dob = COALESCE(?, dob),
                    latest_age = COALESCE(?, latest_age),
                    latest_team_code = ?,
                    last_imported_at = ?
                WHERE member_key = ?
                """,
                (
                    usaswimming_id,
                    club_swimmer_id,
                    athlete_name,
                    gender,
                    last_name,
                    first_name,
                    preferred_name,
                    middle_initial,
                    dob,
                    latest_age,
                    latest_team_code,
                    last_imported_at,
                    member_key,
                ),
            )
        else:
            connection.execute(
                """
                INSERT INTO import_identities (
                    member_key, usaswimming_id, club_swimmer_id, athlete_name, gender, last_name, first_name,
                    preferred_name, middle_initial, dob, latest_age, latest_team_code, last_imported_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                row,
            )
    connection.executemany(
        """
        INSERT INTO identity_evidence (
            source_file, line_number, member_key, usaswimming_id, club_swimmer_id, source_member_number, gender,
            last_name, first_name, preferred_name, middle_initial, age, dob, team_code,
            raw_record, imported_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        swimmer_record_rows,
    )
    existing_import = connection.execute(
        "SELECT 1 FROM source_summaries WHERE source_file = ?",
        (source_file,),
    ).fetchone()
    if existing_import:
        connection.execute(
            "UPDATE source_summaries SET imported_at = ?, row_count = ? WHERE source_file = ?",
            (imported_at, len(swimmer_rows), source_file),
        )
    else:
        connection.execute(
            "INSERT INTO source_summaries (source_file, imported_at, row_count) VALUES (?, ?, ?)",
            (source_file, imported_at, len(swimmer_rows)),
        )
    connection.execute(
        """
        DELETE FROM import_identities
        WHERE member_key NOT IN (
            SELECT DISTINCT member_key
            FROM identity_evidence
        )
        """
    )
    return len(swimmer_record_rows)


def write_meet_results(
    roster_connection: sqlite3.Connection,
    *,
    source_file: str,
    meet: ParsedMeet,
    swimmer_ids_by_member: dict[tuple[str, str], int],
    parsed_results: Iterable[ParsedResult],
    source_kind: str = "hy3",
    source_hash: str | None = None,
) -> int:
    from swimresults.shared.result_flags import normalize_result_flags

    meet_id = build_meet_id(meet)
    register_canonical_meet(roster_connection, meet, meet_id, source_hash)
    season_id = derive_season_id(meet.start_date)

    roster_connection.execute(
        "DELETE FROM imported_meet_event_eligibility WHERE source_file = ? AND meet_id = ?",
        (source_file, meet_id),
    )
    eligibility_rows = {
        (result.gender, minimum, maximum)
        for result in parsed_results
        if result.gender in {"M", "F"}
        and result.event_age is not None
        and (bounds := event_age_bounds(result.event_age)) is not None
        for minimum, maximum in (bounds,)
    }
    roster_connection.executemany(
        """
        INSERT INTO imported_meet_event_eligibility (
            source_file, meet_id, gender, low_age, high_age
        ) VALUES (?, ?, ?, ?, ?)
        """,
        [
            (source_file, meet_id, gender, minimum, maximum)
            for gender, minimum, maximum in eligibility_rows
        ],
    )

    # Refresh rows for this meet so re-imports produce a clean slate.
    roster_connection.execute(
        "DELETE FROM results WHERE meet_id = ? AND source_url = ?",
        (meet_id, source_file),
    )
    roster_connection.execute(
        "DELETE FROM swimmer_meets WHERE meet_id = ? AND source_url = ?",
        (meet_id, source_file),
    )

    written = 0
    swimmer_meet_seen: set[int] = set()
    for result in parsed_results:
        swimmer_id = swimmer_ids_by_member.get(
            (normalize_team_code(result.team_code), result.member_number)
        )
        if swimmer_id is None:
            continue
        event_id = build_event_id(
            stroke_letter=result.stroke_letter,
            distance=result.distance,
            course=result.course,
        )
        event_name = build_event_name(
            stroke_letter=result.stroke_letter,
            distance=result.distance,
        )
        time_text = format_time_text(result.time_seconds)
        round_name = ROUND_LETTER_TO_NAME[result.round_letter]
        result_url = f"{source_kind}://{swimmer_id}/{meet_id}/{event_id}/{round_name}"

        if swimmer_id not in swimmer_meet_seen:
            roster_connection.execute(
                """
                INSERT OR REPLACE INTO swimmer_meets
                    (swimmer_id, meet_id, meet_name, meet_date, meet_url, source_url)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    swimmer_id,
                    meet_id,
                    meet.name or f"Meet {meet_id}",
                    meet.start_date or None,
                    f"{source_kind}://{meet_id}",
                    source_file,
                ),
            )
            swimmer_meet_seen.add(swimmer_id)

        roster_connection.execute(
            """
            DELETE FROM results
            WHERE swimmer_id = ? AND meet_id = ? AND event_id = ? AND round_name = ?
              AND ABS(COALESCE(time_seconds, -1) - ?) < 0.005
            """,
            (swimmer_id, meet_id, event_id, round_name, result.time_seconds),
        )
        roster_connection.execute(
            """
            INSERT OR REPLACE INTO results (
                swimmer_id, meet_id, season_id, swimmer_age, event_age,
                event_id, event_name, event_course, event_distance, event_stroke,
                num_legs, round_name, time_text, time_seconds,
                place_text, improvement_text, flags, result_url, source_url
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                swimmer_id,
                meet_id,
                season_id,
                result.swimmer_age,
                result.event_age,
                event_id,
                event_name,
                result.course,
                result.distance,
                str(STROKE_LETTER_TO_INT.get(result.stroke_letter, "")),
                1,
                round_name,
                time_text,
                result.time_seconds,
                None,
                None,
                normalize_result_flags(result.flags),
                result_url,
                source_file,
            ),
        )
        written += 1
    retain_result_evidence(roster_connection, source_file, meet_id)
    return written


def _fetch_swimmer_ids_by_member_number(
    connection: sqlite3.Connection,
    *,
    source_file: str,
) -> dict[tuple[str, str], int]:
    # identity_evidence is the canonical mapping from member_number (HY3
    # per-team ID on D1 rows) to the upserted swimmer profile.
    rows = connection.execute(
        """
        SELECT
            r.team_code,
            r.source_member_number AS member_number,
            m.club_swimmer_id AS swimmer_id
        FROM identity_evidence r
        JOIN import_identities m ON m.member_key = r.member_key
        WHERE r.source_file = ?
          AND m.club_swimmer_id IS NOT NULL
        """,
        (source_file,),
    ).fetchall()
    mapping: dict[tuple[str, str], int] = {}
    for row in rows:
        member = row["member_number"]
        swimmer_id = row["swimmer_id"]
        if not member or swimmer_id is None:
            continue
        mapping[(normalize_team_code(row["team_code"]), str(member))] = int(swimmer_id)
    return mapping


def fetch_swimmer_rows(
    connection: sqlite3.Connection,
    *,
    source_files: Iterable[str] | None = None,
) -> list[sqlite3.Row]:
    query = """
        SELECT
            source_file,
            line_number,
            member_key,
            usaswimming_id,
            club_swimmer_id,
            source_member_number,
            gender,
            last_name,
            first_name,
            preferred_name,
            middle_initial,
            age,
            dob,
            team_code
        FROM identity_evidence
    """
    params: list[str] = []
    selected_files = list(source_files or [])
    if selected_files:
        placeholders = ",".join("?" for _ in selected_files)
        query += f" WHERE source_file IN ({placeholders})"
        params.extend(selected_files)
    query += " ORDER BY source_file, team_code, last_name, first_name, line_number"
    return connection.execute(query, params).fetchall()


def fetch_member_summaries(
    connection: sqlite3.Connection,
    *,
    search: str = "",
    source_file: str = "",
    limit: int = 200,
) -> list[sqlite3.Row]:
    like_search = f"%{search.strip()}%"
    return connection.execute(
        """
        SELECT
            m.member_key,
            m.usaswimming_id,
            m.club_swimmer_id,
            m.athlete_name,
            m.gender,
            m.last_name,
            m.first_name,
            m.preferred_name,
            m.middle_initial,
            m.dob,
            m.latest_age,
            m.latest_team_code,
            m.last_imported_at,
            COUNT(r.line_number) AS record_count,
            COUNT(DISTINCT r.source_file) AS source_count
        FROM import_identities m
        LEFT JOIN identity_evidence r ON r.member_key = m.member_key
        WHERE (
            ? = ''
            OR m.last_name LIKE ?
            OR m.first_name LIKE ?
            OR m.preferred_name LIKE ?
            OR COALESCE(m.usaswimming_id, '') LIKE ?
            OR m.latest_team_code LIKE ?
        )
          AND (
            ? = ''
            OR EXISTS (
                SELECT 1
                FROM identity_evidence sr
                WHERE sr.member_key = m.member_key
                  AND sr.source_file = ?
            )
          )
        GROUP BY
            m.member_key,
            m.usaswimming_id,
            m.gender,
            m.last_name,
            m.first_name,
            m.preferred_name,
            m.middle_initial,
            m.dob,
            m.latest_age,
            m.latest_team_code,
            m.last_imported_at
        ORDER BY
            CASE WHEN m.usaswimming_id IS NULL OR m.usaswimming_id = '' THEN 1 ELSE 0 END,
            m.usaswimming_id ASC,
            m.last_name ASC,
            m.first_name ASC,
            m.member_key ASC
        LIMIT ?
        """,
        (
            search.strip(),
            like_search,
            like_search,
            like_search,
            like_search,
            like_search,
            source_file,
            source_file,
            limit,
        ),
    ).fetchall()


def fetch_member_records(
    connection: sqlite3.Connection, member_key: str
) -> list[sqlite3.Row]:
    return connection.execute(
        """
        SELECT
            source_file,
            line_number,
            member_key,
            usaswimming_id,
            club_swimmer_id,
            source_member_number,
            gender,
            last_name,
            first_name,
            preferred_name,
            middle_initial,
            age,
            dob,
            team_code,
            imported_at,
            raw_record
        FROM identity_evidence
        WHERE member_key = ?
        ORDER BY imported_at DESC, source_file ASC, line_number ASC
        """,
        (member_key,),
    ).fetchall()


def fetch_import_rows(
    connection: sqlite3.Connection, *, limit: int = 25
) -> list[sqlite3.Row]:
    return connection.execute(
        """
        SELECT source_file, imported_at, row_count
        FROM source_summaries
        ORDER BY imported_at DESC, source_file ASC
        LIMIT ?
        """,
        (limit,),
    ).fetchall()


def configured_team_codes(connection):
    row = connection.execute(
        "SELECT team_codes FROM main.clubs WHERE club_id=(SELECT club_id FROM current_club)"
    ).fetchone()
    codes = {
        value.strip() for value in (row[0] if row else "").split(",") if value.strip()
    }
    if not codes:
        raise ValueError("Configure club team codes before importing results.")
    return codes


def fetch_job_for_path(connection, namespace, path):
    row = connection.execute(
        "SELECT * FROM main.import_jobs WHERE club_namespace=? AND source_file=? ORDER BY job_id DESC LIMIT 1",
        (namespace, str(path.resolve())),
    ).fetchone()
    return dict(row) if row else None


def archived_identity_rows(connection):
    return connection.execute(
        """
            SELECT s.swimmer_id, s.name, s.gender, p.first_name, p.last_name,
                   p.preferred_name, p.birth_date
            FROM swimmers s
            LEFT JOIN swimmer_identity_profiles p ON p.swimmer_id = s.swimmer_id
            WHERE s.last_error IS NULL
              AND EXISTS (
                  SELECT 1
                  FROM team_roster_members archive_member
                  JOIN team_rosters archive_roster
                    ON archive_roster.team_roster_id = archive_member.team_roster_id
                  WHERE archive_roster.roster_kind = 'archive'
                    AND archive_member.swimmer_id = s.swimmer_id
              )
            """
    ).fetchall()


def find_import_swimmer(connection, *, swimmer_id=None, usa_id=None, healthy=False):
    column, value = (
        ("swimmer_id", swimmer_id)
        if swimmer_id is not None
        else ("usaswimming_id", usa_id)
    )
    row = connection.execute(
        f"""SELECT s.swimmer_id,s.name,s.gender,s.swimmer_age,s.usaswimming_id,p.birth_date
        FROM swimmers s LEFT JOIN swimmer_identity_profiles p ON p.swimmer_id=s.swimmer_id
        WHERE s.{column}=?"""
        + (" AND s.last_error IS NULL" if healthy else ""),
        (value,),
    ).fetchone()
    return dict(row) if row else None


def create_import_swimmer(connection, swimmer, *, source_url, imported_at):
    connection.execute(
        """INSERT INTO swimmers(name,gender,hometown,swimmer_age,roster_page,roster_url,swimmer_url,
        last_seen_at,last_synced_at,last_error,usaswimming_id) VALUES (?,?,NULL,?,0,?,?,?,?,NULL,?)""",
        (
            swimmer_display_name(swimmer),
            swimmer.gender,
            swimmer.age,
            source_url,
            source_url,
            imported_at,
            imported_at,
            swimmer.usaswimming_id,
        ),
    )
    return connection.execute(
        "SELECT swimmer_id FROM swimmers WHERE swimmer_url=? ORDER BY swimmer_id DESC LIMIT 1",
        (source_url,),
    ).fetchone()


def register_canonical_meet(connection, meet, meet_id, source_hash=None):
    club_id = connection.execute("SELECT club_id FROM current_club").fetchone()[0]
    existing = connection.execute(
        "SELECT canonical_meet_id FROM main.meet_keys WHERE club_id=? AND meet_id=?",
        (club_id, meet_id),
    ).fetchone()
    if existing:
        canonical_id = existing[0]
    else:
        complete = all(
            (
                meet.name,
                meet.start_date,
                meet.end_date,
                meet.venue,
                meet.canonical_course,
            )
        )
        key = json.dumps(
            ["source", source_hash, meet_id]
            if source_hash
            else [
                "meet",
                meet.name.strip().casefold(),
                meet.start_date,
                meet.end_date,
                meet.venue.strip().casefold(),
                meet.canonical_course,
            ]
            if complete
            else ["club", club_id, meet_id],
            separators=(",", ":"),
        )
        connection.execute(
            "INSERT OR IGNORE INTO main.canonical_meets(identity_key,name,start_date,end_date,venue,course) VALUES (?,?,?,?,?,?)",
            (
                key,
                meet.name,
                meet.start_date,
                meet.end_date,
                meet.venue,
                meet.canonical_course,
            ),
        )
        canonical_id = connection.execute(
            "SELECT canonical_meet_id FROM main.canonical_meets WHERE identity_key=?",
            (key,),
        ).fetchone()[0]
        connection.execute(
            "INSERT INTO main.meet_keys VALUES (?,?,?)",
            (club_id, meet_id, canonical_id),
        )
    connection.execute(
        "UPDATE main.canonical_meets SET end_date=COALESCE(end_date,?),venue=COALESCE(venue,?),course=COALESCE(course,?) WHERE canonical_meet_id=?",
        (meet.end_date, meet.venue, meet.canonical_course, canonical_id),
    )


def renew_job_lease(connection, job, lease_until):
    connection.execute(
        "UPDATE main.import_jobs SET lease_until=? WHERE job_id=? AND lease_token=?",
        (lease_until, job["job_id"], job["lease_token"]),
    )


def job_has_lease(connection, job):
    return (
        connection.execute(
            "SELECT 1 FROM main.import_jobs WHERE job_id=? AND lease_token=?",
            (job["job_id"], job["lease_token"]),
        ).fetchone()
        is not None
    )


def submission_page(connection, namespace, *, after, limit, ids=()):
    clause = " AND job_id IN (" + ",".join("?" for _ in ids) + ")" if ids else ""
    return [
        dict(row)
        for row in connection.execute(
            "SELECT job_id,source_file,status,created_at,updated_at,completed_run_id,error_message,decisions_json!='{}' AS is_approved FROM main.import_jobs WHERE club_namespace=? AND job_id>?"
            + clause
            + " ORDER BY job_id LIMIT ?",
            (namespace, after, *ids, limit),
        )
    ]


def worker_status(connection):
    return connection.execute(
        "SELECT MAX(heartbeat_at) FROM main.import_worker_status"
    ).fetchone()[0]


def processing_pending(connection, now):
    return (
        connection.execute(
            "SELECT 1 FROM main.import_jobs WHERE status IN ('uploaded','ready') OR (status IN ('parsing','importing') AND lease_until < ?) LIMIT 1",
            (now,),
        ).fetchone()
        is not None
    )


def worker_heartbeat(connection, worker_id, now):
    connection.execute(
        "INSERT INTO main.import_worker_status VALUES (?,?) ON CONFLICT(worker_id) DO UPDATE SET heartbeat_at=excluded.heartbeat_at",
        (worker_id, now),
    )


def replace_unapplied_source(connection, namespace, job_id, path, context):
    connection.execute(
        """UPDATE main.import_jobs SET source_file=?,context_json=? WHERE club_namespace=? AND job_id=?
        AND (completed_run_id IS NULL OR completed_run_id IN (SELECT import_run_id FROM import_runs WHERE status='deleted'))""",
        (str(path.resolve()), json.dumps(context), namespace, job_id),
    )


def submission_import_deleted(connection, job):
    return (
        connection.execute(
            "SELECT 1 FROM import_runs WHERE import_run_id=? AND status='deleted'",
            (job["completed_run_id"],),
        ).fetchone()
        is not None
    )
