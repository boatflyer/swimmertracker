from __future__ import annotations

import sqlite3
from datetime import date
from typing import Any

from shared.roster_scope import active_swimmer_filter_sql
from shared.season import meet_course_type_for_date


def list_planned_meets(connection: sqlite3.Connection) -> list[dict[str, Any]]:
    active_sql, active_params = active_swimmer_filter_sql(connection, "s.swimmer_id")
    rows = connection.execute(
        f"""
        SELECT
            m.*,
            (SELECT COUNT(*) FROM swimmers s WHERE s.last_error IS NULL AND {active_sql}) AS swimmer_count,
            (SELECT COUNT(DISTINCT e.swimmer_id) FROM planned_meet_entries e JOIN swimmers s ON s.swimmer_id = e.swimmer_id WHERE e.planned_meet_id = m.planned_meet_id AND {active_sql}) AS entered_swimmer_count,
            (SELECT COUNT(*) FROM planned_meet_entries e JOIN swimmers s ON s.swimmer_id = e.swimmer_id WHERE e.planned_meet_id = m.planned_meet_id AND {active_sql}) AS entry_count,
            (SELECT COUNT(DISTINCT l.imported_meet_id) FROM planned_meet_result_links l WHERE l.planned_meet_id = m.planned_meet_id) AS imported_meet_count
        FROM planned_meets m
        ORDER BY m.start_date ASC, m.name COLLATE NOCASE
        """,
        (*active_params, *active_params, *active_params),
    ).fetchall()
    return [dict(row) for row in rows]


def fetch_planned_meet(connection: sqlite3.Connection, planned_meet_id: int) -> dict[str, Any] | None:
    active_sql, active_params = active_swimmer_filter_sql(connection, "s.swimmer_id")
    row = connection.execute(
        f"""
        SELECT
            m.*,
            (SELECT COUNT(*) FROM swimmers s WHERE s.last_error IS NULL AND {active_sql}) AS swimmer_count,
            (SELECT COUNT(DISTINCT e.swimmer_id) FROM planned_meet_entries e JOIN swimmers s ON s.swimmer_id = e.swimmer_id WHERE e.planned_meet_id = m.planned_meet_id AND {active_sql}) AS entered_swimmer_count,
            (SELECT COUNT(*) FROM planned_meet_entries e JOIN swimmers s ON s.swimmer_id = e.swimmer_id WHERE e.planned_meet_id = m.planned_meet_id AND {active_sql}) AS entry_count,
            (SELECT COUNT(DISTINCT l.imported_meet_id) FROM planned_meet_result_links l WHERE l.planned_meet_id = m.planned_meet_id) AS imported_meet_count
        FROM planned_meets m
        WHERE m.planned_meet_id = ?
        """,
        (*active_params, *active_params, *active_params, planned_meet_id),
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
        ):
            connection.execute(f"DELETE FROM {table} WHERE planned_meet_id = ?", (planned_meet_id,))
        connection.execute("DELETE FROM planned_meets WHERE planned_meet_id = ?", (planned_meet_id,))
        connection.commit()
    except Exception:
        connection.rollback()
        raise


def list_meet_entry_swimmers(connection: sqlite3.Connection, planned_meet_id: int) -> list[dict[str, Any]]:
    meet = connection.execute(
        "SELECT season_id, start_date FROM planned_meets WHERE planned_meet_id = ?",
        (planned_meet_id,),
    ).fetchone()
    if meet is None:
        return []
    active_sql, active_params = active_swimmer_filter_sql(
        connection,
        "s.swimmer_id",
        season_id=int(meet["season_id"]) if meet["season_id"] is not None else None,
        course_type=meet_course_type_for_date(date.fromisoformat(str(meet["start_date"]))),
    )
    rows = connection.execute(
        f"""
        SELECT
            ? AS planned_meet_id,
            s.swimmer_id,
            s.name,
            s.gender,
            s.swimmer_age,
            p.birth_date,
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
        LEFT JOIN swimmer_identity_profiles p ON p.swimmer_id = s.swimmer_id
        WHERE s.last_error IS NULL
          AND {active_sql}
        ORDER BY s.name COLLATE NOCASE
        """,
        (planned_meet_id, planned_meet_id, planned_meet_id, *active_params),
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
    active_sql, active_params = active_swimmer_filter_sql(connection, "s.swimmer_id")
    rows = connection.execute(
        f"""
        SELECT e.planned_meet_id, e.swimmer_id, e.event_key, e.entry_status, e.seed_time, e.notes, e.updated_at, e.updated_by
        FROM planned_meet_entries e
        JOIN swimmers s ON s.swimmer_id = e.swimmer_id
        WHERE e.planned_meet_id = ? AND e.entry_status = 'entered' AND {active_sql}
        ORDER BY e.swimmer_id, e.event_key
        """,
        (planned_meet_id, *active_params),
    ).fetchall()
    return [dict(row) for row in rows]


def list_planned_meet_result_entries(connection: sqlite3.Connection, planned_meet_id: int) -> list[dict[str, Any]]:
    meet = connection.execute(
        "SELECT season_id, start_date FROM planned_meets WHERE planned_meet_id = ?",
        (planned_meet_id,),
    ).fetchone()
    if meet is None:
        return []
    active_sql, active_params = active_swimmer_filter_sql(
        connection,
        "s.swimmer_id",
        season_id=int(meet["season_id"]) if meet["season_id"] is not None else None,
        course_type=meet_course_type_for_date(date.fromisoformat(str(meet["start_date"]))),
    )
    rows = connection.execute(
        f"""
        SELECT DISTINCT
            link.planned_meet_id,
            result.swimmer_id,
            CAST(result.event_distance AS TEXT) || ' ' || CASE result.event_stroke
                WHEN '1' THEN 'FR'
                WHEN '2' THEN 'BK'
                WHEN '3' THEN 'BR'
                WHEN '4' THEN 'FL'
                WHEN '5' THEN 'IM'
            END AS event_key,
            'entered' AS entry_status
        FROM planned_meet_result_links link
        JOIN results result
          ON result.meet_id = link.imported_meet_id
         AND result.source_url = link.source_file
        JOIN swimmers s ON s.swimmer_id = result.swimmer_id
        WHERE link.planned_meet_id = ?
          AND result.event_stroke IN ('1', '2', '3', '4', '5')
          AND result.event_distance IS NOT NULL
          AND s.last_error IS NULL
          AND {active_sql}
        ORDER BY result.swimmer_id, result.event_name
        """,
        (planned_meet_id, *active_params),
    ).fetchall()
    return [dict(row) for row in rows]


def replace_planned_meet_entries(
    connection: sqlite3.Connection,
    planned_meet_id: int,
    entries: list[tuple[int, str]],
    *,
    updated_at: str,
    actor: str,
    visible_swimmer_ids: set[int],
) -> None:
    connection.execute("BEGIN IMMEDIATE")
    try:
        if visible_swimmer_ids:
            placeholders = ", ".join("?" for _ in visible_swimmer_ids)
            connection.execute(
                f"DELETE FROM planned_meet_entries WHERE planned_meet_id = ? AND swimmer_id IN ({placeholders})",
                (planned_meet_id, *sorted(visible_swimmer_ids)),
            )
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
