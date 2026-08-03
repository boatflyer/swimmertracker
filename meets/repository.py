from __future__ import annotations

import sqlite3
from typing import Any


def list_planned_meets(connection: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = connection.execute(
        """
        SELECT
            m.*,
            COUNT(DISTINCT a.swimmer_id) AS swimmer_count,
            COUNT(DISTINCT CASE WHEN a.attendance_status = 'attending' THEN a.swimmer_id END) AS attending_count,
            COUNT(DISTINCT CASE WHEN a.attendance_status = 'not_attending' THEN a.swimmer_id END) AS not_attending_count,
            COUNT(DISTINCT CASE WHEN a.attendance_status = 'undecided' THEN a.swimmer_id END) AS undecided_count,
            COUNT(DISTINCT l.imported_meet_id) AS imported_meet_count
        FROM planned_meets m
        LEFT JOIN planned_meet_attendance a ON a.planned_meet_id = m.planned_meet_id
        LEFT JOIN planned_meet_result_links l ON l.planned_meet_id = m.planned_meet_id
        GROUP BY m.planned_meet_id
        ORDER BY m.start_date ASC, m.name COLLATE NOCASE
        """
    ).fetchall()
    return [dict(row) for row in rows]


def fetch_planned_meet(connection: sqlite3.Connection, planned_meet_id: int) -> dict[str, Any] | None:
    row = connection.execute(
        "SELECT * FROM planned_meets WHERE planned_meet_id = ?",
        (planned_meet_id,),
    ).fetchone()
    return dict(row) if row else None


def create_planned_meet(connection: sqlite3.Connection, values: dict[str, Any]) -> int:
    connection.execute("BEGIN IMMEDIATE")
    try:
        connection.execute(
            """
            INSERT INTO planned_meets (
                name, start_date, end_date, venue, course, entry_deadline, notes,
                status, season_id, created_at, created_by, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                values["name"], values["start_date"], values.get("end_date"), values.get("venue"),
                values.get("course"), values.get("entry_deadline"), values.get("notes"), values["status"],
                values.get("season_id"), values["created_at"], values["created_by"], values["updated_at"],
            ),
        )
        row = connection.execute(
            """
            SELECT planned_meet_id FROM planned_meets
            WHERE name = ? AND start_date = ? AND created_at = ?
            ORDER BY planned_meet_id DESC LIMIT 1
            """,
            (values["name"], values["start_date"], values["created_at"]),
        ).fetchone()
        if row is None:
            raise RuntimeError("The meet was saved but could not be reopened.")
        connection.commit()
        return int(row["planned_meet_id"])
    except Exception:
        connection.rollback()
        raise


def update_planned_meet(connection: sqlite3.Connection, planned_meet_id: int, values: dict[str, Any]) -> None:
    connection.execute(
        """
        UPDATE planned_meets
        SET name = ?, start_date = ?, end_date = ?, venue = ?, course = ?, entry_deadline = ?,
            notes = ?, status = ?, season_id = ?, updated_at = ?
        WHERE planned_meet_id = ?
        """,
        (
            values["name"], values["start_date"], values.get("end_date"), values.get("venue"),
            values.get("course"), values.get("entry_deadline"), values.get("notes"), values["status"],
            values.get("season_id"), values["updated_at"], planned_meet_id,
        ),
    )
    connection.commit()


def delete_planned_meet(connection: sqlite3.Connection, planned_meet_id: int) -> None:
    connection.execute("BEGIN IMMEDIATE")
    try:
        for table in ("planned_meet_result_links", "planned_meet_attendance", "planned_meet_groups"):
            connection.execute(f"DELETE FROM {table} WHERE planned_meet_id = ?", (planned_meet_id,))
        connection.execute("DELETE FROM planned_meets WHERE planned_meet_id = ?", (planned_meet_id,))
        connection.commit()
    except Exception:
        connection.rollback()
        raise


def list_meet_attendance(connection: sqlite3.Connection, planned_meet_id: int) -> list[dict[str, Any]]:
    rows = connection.execute(
        """
        SELECT
            a.planned_meet_id, a.swimmer_id, a.attendance_status, a.source_group_id,
            a.added_manually, a.updated_at, a.updated_by, s.name, s.gender, s.swimmer_age,
            g.name AS source_group_name,
            EXISTS (
                SELECT 1
                FROM planned_meet_result_links link
                JOIN results result
                  ON result.meet_id = link.imported_meet_id
                 AND result.source_url = link.source_file
                WHERE link.planned_meet_id = a.planned_meet_id
                  AND result.swimmer_id = a.swimmer_id
            ) AS has_individual_result
        FROM planned_meet_attendance a
        JOIN swimmers s ON s.swimmer_id = a.swimmer_id
        LEFT JOIN swimmer_groups g ON g.group_id = a.source_group_id
        WHERE a.planned_meet_id = ?
        ORDER BY s.name COLLATE NOCASE
        """,
        (planned_meet_id,),
    ).fetchall()
    return [dict(row) for row in rows]


def replace_attendance_statuses(
    connection: sqlite3.Connection,
    planned_meet_id: int,
    statuses: dict[int, str],
    *,
    updated_at: str,
    actor: str,
) -> None:
    connection.execute("BEGIN IMMEDIATE")
    try:
        connection.executemany(
            """
            UPDATE planned_meet_attendance
            SET attendance_status = ?, updated_at = ?, updated_by = ?
            WHERE planned_meet_id = ? AND swimmer_id = ?
            """,
            [(status, updated_at, actor, planned_meet_id, swimmer_id) for swimmer_id, status in statuses.items()],
        )
        connection.commit()
    except Exception:
        connection.rollback()
        raise


def add_manual_attendees(
    connection: sqlite3.Connection,
    planned_meet_id: int,
    swimmer_ids: list[int],
    *,
    updated_at: str,
    actor: str,
) -> int:
    selected = sorted(set(swimmer_ids))
    if not selected:
        return 0
    connection.execute("BEGIN IMMEDIATE")
    try:
        changes_before = connection.total_changes
        connection.executemany(
            """
            INSERT OR IGNORE INTO planned_meet_attendance (
                planned_meet_id, swimmer_id, attendance_status, source_group_id,
                added_manually, updated_at, updated_by
            )
            SELECT ?, swimmer_id, 'undecided', NULL, 1, ?, ?
            FROM swimmers
            WHERE swimmer_id = ? AND last_error IS NULL
            """,
            [(planned_meet_id, updated_at, actor, swimmer_id) for swimmer_id in selected],
        )
        added_count = connection.total_changes - changes_before
        connection.commit()
        return added_count
    except Exception:
        connection.rollback()
        raise


def list_available_swimmers(connection: sqlite3.Connection, planned_meet_id: int) -> list[dict[str, Any]]:
    rows = connection.execute(
        """
        SELECT s.swimmer_id, s.name, s.gender, s.swimmer_age
        FROM swimmers s
        WHERE s.last_error IS NULL
          AND NOT EXISTS (
              SELECT 1 FROM planned_meet_attendance a
              WHERE a.planned_meet_id = ? AND a.swimmer_id = s.swimmer_id
          )
        ORDER BY s.name COLLATE NOCASE
        """,
        (planned_meet_id,),
    ).fetchall()
    return [dict(row) for row in rows]


def link_imported_meet(
    connection: sqlite3.Connection,
    *,
    planned_meet_id: int,
    imported_meet_id: int,
    source_file: str,
    linked_at: str,
    actor: str,
) -> None:
    connection.execute(
        """
        INSERT OR REPLACE INTO planned_meet_result_links (
            planned_meet_id, imported_meet_id, source_file, linked_at, linked_by
        ) VALUES (?, ?, ?, ?, ?)
        """,
        (planned_meet_id, imported_meet_id, source_file, linked_at, actor),
    )
    connection.execute(
        "UPDATE planned_meets SET status = 'completed', updated_at = ? WHERE planned_meet_id = ?",
        (linked_at, planned_meet_id),
    )
    connection.commit()
