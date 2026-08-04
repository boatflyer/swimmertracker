from __future__ import annotations

import sqlite3
from typing import Any


def list_planned_meets(connection: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = connection.execute(
        """
        SELECT
            m.*,
            (SELECT COUNT(*) FROM swimmers s WHERE s.last_error IS NULL) AS swimmer_count,
            COUNT(DISTINCT a.swimmer_id) AS attending_count,
            (SELECT COUNT(*) FROM swimmers s WHERE s.last_error IS NULL) - COUNT(DISTINCT a.swimmer_id) AS not_attending_count,
            0 AS undecided_count,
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
        """
        SELECT
            m.*,
            (SELECT COUNT(*) FROM swimmers s WHERE s.last_error IS NULL) AS swimmer_count,
            COUNT(DISTINCT a.swimmer_id) AS attending_count,
            (SELECT COUNT(*) FROM swimmers s WHERE s.last_error IS NULL) - COUNT(DISTINCT a.swimmer_id) AS not_attending_count,
            0 AS undecided_count,
            COUNT(DISTINCT l.imported_meet_id) AS imported_meet_count
        FROM planned_meets m
        LEFT JOIN planned_meet_attendance a ON a.planned_meet_id = m.planned_meet_id
        LEFT JOIN planned_meet_result_links l ON l.planned_meet_id = m.planned_meet_id
        WHERE m.planned_meet_id = ?
        GROUP BY m.planned_meet_id
        """,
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
        for table in (
            "planned_meet_entries",
            "planned_meet_events",
            "planned_meet_result_links",
            "planned_meet_attendance",
            "planned_meet_groups",
        ):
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
            ? AS planned_meet_id,
            s.swimmer_id,
            CASE WHEN a.swimmer_id IS NULL THEN 'not_attending' ELSE 'attending' END AS attendance_status,
            a.updated_at,
            a.updated_by,
            s.name,
            s.gender,
            s.swimmer_age,
            p.birth_date,
            GROUP_CONCAT(DISTINCT g.name) AS group_names,
            EXISTS (
                SELECT 1
                FROM planned_meet_entries entry
                WHERE entry.planned_meet_id = ?
                  AND entry.swimmer_id = s.swimmer_id
                  AND entry.entry_status = 'entered'
            ) AS has_entries,
            EXISTS (
                SELECT 1
                FROM planned_meet_result_links link
                JOIN results result
                  ON result.meet_id = link.imported_meet_id
                 AND result.source_url = link.source_file
                WHERE link.planned_meet_id = ?
                  AND result.swimmer_id = s.swimmer_id
            ) AS has_individual_result
        FROM swimmers s
        LEFT JOIN planned_meet_attendance a
          ON a.planned_meet_id = ?
         AND a.swimmer_id = s.swimmer_id
        LEFT JOIN swimmer_group_members gm ON gm.swimmer_id = s.swimmer_id
        LEFT JOIN swimmer_groups g ON g.group_id = gm.group_id
        LEFT JOIN swimmer_identity_profiles p ON p.swimmer_id = s.swimmer_id
        WHERE s.last_error IS NULL
        GROUP BY
            s.swimmer_id, a.swimmer_id, a.updated_at, a.updated_by,
            s.name, s.gender, s.swimmer_age, p.birth_date
        ORDER BY s.name COLLATE NOCASE
        """,
        (planned_meet_id, planned_meet_id, planned_meet_id, planned_meet_id),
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
        attending_ids = sorted(
            swimmer_id for swimmer_id, status in statuses.items() if status == "attending"
        )
        connection.execute(
            "DELETE FROM planned_meet_attendance WHERE planned_meet_id = ?",
            (planned_meet_id,),
        )
        if attending_ids:
            placeholders = ", ".join("?" for _ in attending_ids)
            connection.execute(
                f"DELETE FROM planned_meet_entries WHERE planned_meet_id = ? AND swimmer_id NOT IN ({placeholders})",
                (planned_meet_id, *attending_ids),
            )
        else:
            connection.execute(
                "DELETE FROM planned_meet_entries WHERE planned_meet_id = ?",
                (planned_meet_id,),
            )
        connection.executemany(
            """
            INSERT INTO planned_meet_attendance (
                planned_meet_id, swimmer_id, attendance_status, source_group_id,
                added_manually, updated_at, updated_by
            )
            SELECT ?, swimmer_id, 'attending', NULL, 1, ?, ?
            FROM swimmers
            WHERE swimmer_id = ? AND last_error IS NULL
            """,
            [(planned_meet_id, updated_at, actor, swimmer_id) for swimmer_id in attending_ids],
        )
        connection.commit()
    except Exception:
        connection.rollback()
        raise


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


def list_planned_meet_events(connection: sqlite3.Connection, planned_meet_id: int) -> list[dict[str, Any]]:
    rows = connection.execute(
        """
        SELECT planned_meet_id, event_key, event_distance, event_stroke, course, is_relay, sort_order
        FROM planned_meet_events
        WHERE planned_meet_id = ?
        ORDER BY sort_order, event_distance, event_stroke
        """,
        (planned_meet_id,),
    ).fetchall()
    return [dict(row) for row in rows]


def replace_planned_meet_events(
    connection: sqlite3.Connection,
    planned_meet_id: int,
    events: list[dict[str, Any]],
) -> None:
    connection.execute("BEGIN IMMEDIATE")
    try:
        connection.execute("DELETE FROM planned_meet_events WHERE planned_meet_id = ?", (planned_meet_id,))
        connection.executemany(
            """
            INSERT INTO planned_meet_events (
                planned_meet_id, event_key, event_distance, event_stroke, course, is_relay, sort_order
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    planned_meet_id,
                    event["event_key"],
                    event["distance"],
                    event["stroke"],
                    event["course"],
                    1 if event.get("is_relay") else 0,
                    index,
                )
                for index, event in enumerate(events)
            ],
        )
        selected_keys = [str(event["event_key"]) for event in events]
        if selected_keys:
            placeholders = ", ".join("?" for _ in selected_keys)
            connection.execute(
                f"DELETE FROM planned_meet_entries WHERE planned_meet_id = ? AND event_key NOT IN ({placeholders})",
                (planned_meet_id, *selected_keys),
            )
        else:
            connection.execute("DELETE FROM planned_meet_entries WHERE planned_meet_id = ?", (planned_meet_id,))
        connection.commit()
    except Exception:
        connection.rollback()
        raise


def list_planned_meet_entries(connection: sqlite3.Connection, planned_meet_id: int) -> list[dict[str, Any]]:
    rows = connection.execute(
        """
        SELECT planned_meet_id, swimmer_id, event_key, entry_status, seed_time, notes, updated_at, updated_by
        FROM planned_meet_entries
        WHERE planned_meet_id = ? AND entry_status = 'entered'
        ORDER BY swimmer_id, event_key
        """,
        (planned_meet_id,),
    ).fetchall()
    return [dict(row) for row in rows]


def replace_planned_meet_entries(
    connection: sqlite3.Connection,
    planned_meet_id: int,
    entries: list[tuple[int, str]],
    *,
    updated_at: str,
    actor: str,
) -> None:
    connection.execute("BEGIN IMMEDIATE")
    try:
        connection.execute("DELETE FROM planned_meet_entries WHERE planned_meet_id = ?", (planned_meet_id,))
        connection.executemany(
            """
            INSERT INTO planned_meet_entries (
                planned_meet_id, swimmer_id, event_key, entry_status,
                seed_time, notes, updated_at, updated_by
            ) VALUES (?, ?, ?, 'entered', NULL, NULL, ?, ?)
            """,
            [(planned_meet_id, swimmer_id, event_key, updated_at, actor) for swimmer_id, event_key in entries],
        )
        connection.commit()
    except Exception:
        connection.rollback()
        raise
