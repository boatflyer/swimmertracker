from __future__ import annotations

import sqlite3
from typing import Any


def fetch_identity_alias(connection: sqlite3.Connection, source_kind: str, source_key: str) -> dict[str, Any] | None:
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
        decision, swimmer_id, source_name, source_gender, source_birth_date,
        source_team_code, created_at, created_by,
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
                first_name or existing["first_name"], last_name or existing["last_name"],
                preferred_name or existing["preferred_name"], birth_date or existing["birth_date"],
                updated_at, swimmer_id,
            ),
        )


def create_import_run(connection: sqlite3.Connection, values: dict[str, Any]) -> int:
    connection.execute(
        """
        INSERT INTO import_runs (
            source_kind, source_file, source_hash, meet_name, meet_start_date, mode, status,
            planned_meet_id, swimmer_rows, matched_rows, created_profiles, excluded_rows,
            results_written, error_message, created_at, created_by, completed_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            values["source_kind"], values["source_file"], values["source_hash"], values.get("meet_name"),
            values.get("meet_start_date"), values["mode"], values["status"], values.get("planned_meet_id"),
            values.get("swimmer_rows", 0), values.get("matched_rows", 0), values.get("created_profiles", 0),
            values.get("excluded_rows", 0), values.get("results_written", 0), values.get("error_message"),
            values["created_at"], values["created_by"], values.get("completed_at"),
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
    connection.commit()
    return int(row["import_run_id"])


def list_import_runs(connection: sqlite3.Connection, *, limit: int = 50) -> list[dict[str, Any]]:
    rows = connection.execute(
        """
        SELECT r.*, m.name AS planned_meet_name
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


def list_import_runs_by_ids(connection: sqlite3.Connection, import_run_ids: list[int]) -> list[dict[str, Any]]:
    if not import_run_ids:
        return []
    placeholders = ", ".join("?" for _ in import_run_ids)
    rows = connection.execute(
        f"SELECT * FROM import_runs WHERE import_run_id IN ({placeholders}) ORDER BY import_run_id",
        import_run_ids,
    ).fetchall()
    return [dict(row) for row in rows]


def find_import_by_hash(connection: sqlite3.Connection, source_hash: str) -> dict[str, Any] | None:
    row = connection.execute(
        """
        SELECT * FROM import_runs
        WHERE source_hash = ? AND status = 'completed'
        ORDER BY created_at DESC LIMIT 1
        """,
        (source_hash,),
    ).fetchone()
    return dict(row) if row else None
