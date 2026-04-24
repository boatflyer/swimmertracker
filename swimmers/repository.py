from __future__ import annotations

import sqlite3
from typing import Any


def fetch_swimmer_summary_rows(
    connection: sqlite3.Connection,
    *,
    search: str = "",
    gender: str = "",
) -> list[dict[str, Any]]:
    query = """
        WITH swimmer_summary AS (
            SELECT
                s.swimmer_id,
                s.name,
                s.gender,
                s.swimmer_age,
                s.last_synced_at,
                s.last_error,
                COUNT(r.event_id) AS result_count,
                COUNT(DISTINCT r.event_id) AS event_count,
                COUNT(DISTINCT r.meet_id) AS meet_count,
                MAX(m.meet_date) AS latest_meet_date,
                GROUP_CONCAT(DISTINCT r.event_course) AS courses
            FROM swimmers s
            LEFT JOIN results r ON r.swimmer_id = s.swimmer_id
            LEFT JOIN swimmer_meets m ON m.swimmer_id = r.swimmer_id AND m.meet_id = r.meet_id
            WHERE (? = '' OR s.name LIKE ?)
              AND (? = '' OR s.gender = ?)
            GROUP BY
                s.swimmer_id,
                s.name,
                s.gender,
                s.swimmer_age,
                s.last_synced_at,
                s.last_error
        )
        SELECT *
        FROM swimmer_summary
        ORDER BY
            CASE
                WHEN latest_meet_date IS NULL THEN 1
                ELSE 0
            END,
            latest_meet_date DESC,
            name ASC
    """
    like_search = f"%{search.strip()}%"
    rows = connection.execute(query, (search.strip(), like_search, gender, gender)).fetchall()
    return [dict(row) for row in rows]


def fetch_swimmer_detail_swimmer_row(connection: sqlite3.Connection, swimmer_id: int) -> dict[str, Any] | None:
    row = connection.execute(
        """
        SELECT
            s.swimmer_id,
            s.name,
            s.gender,
            s.swimmer_age,
            s.last_synced_at,
            s.last_error,
            COUNT(r.event_id) AS result_count,
            COUNT(DISTINCT r.event_id) AS event_count,
            COUNT(DISTINCT r.meet_id) AS meet_count
        FROM swimmers s
        LEFT JOIN results r ON r.swimmer_id = s.swimmer_id
        WHERE s.swimmer_id = ?
        GROUP BY s.swimmer_id, s.name, s.gender, s.swimmer_age, s.last_synced_at, s.last_error
        """,
        (swimmer_id,),
    ).fetchone()
    return dict(row) if row else None


def fetch_swimmer_detail_results(
    connection: sqlite3.Connection,
    swimmer_id: int,
    *,
    event_search: str = "",
    course: str = "",
    season_id: str = "",
    pb_only: bool = False,
) -> list[dict[str, Any]]:
    query = """
        SELECT
            r.meet_id,
            r.season_id,
            r.swimmer_age,
            s.swimmer_age AS current_swimmer_age,
            r.event_age,
            r.event_id,
            r.event_name,
            r.event_course,
            r.event_distance,
            r.event_stroke,
            r.num_legs,
            r.round_name,
            r.time_text,
            r.time_seconds,
            r.place_text,
            r.improvement_text,
            r.flags,
            r.result_url,
            r.source_url,
            m.meet_name,
            m.meet_date
        FROM results r
        JOIN swimmers s ON s.swimmer_id = r.swimmer_id
        LEFT JOIN swimmer_meets m ON m.swimmer_id = r.swimmer_id AND m.meet_id = r.meet_id
        WHERE r.swimmer_id = ?
          AND (? = '' OR r.event_name LIKE ?)
          AND (? = '' OR COALESCE(r.event_course, '') = ?)
          AND (? = '' OR CAST(r.season_id AS TEXT) = ?)
          AND (? = 0 OR INSTR(',' || COALESCE(r.flags, '') || ',', ',PB,') > 0)
        ORDER BY
            CASE
                WHEN m.meet_date IS NULL THEN 1
                ELSE 0
            END,
            m.meet_date DESC,
            r.event_name ASC,
            r.time_seconds ASC
    """
    like_event = f"%{event_search.strip()}%"
    rows = connection.execute(
        query,
        (swimmer_id, event_search.strip(), like_event, course, course, season_id, season_id, 1 if pb_only else 0),
    ).fetchall()
    return [dict(row) for row in rows]


def fetch_swimmer_available_courses(connection: sqlite3.Connection, swimmer_id: int) -> list[str]:
    rows = connection.execute(
        "SELECT DISTINCT event_course FROM results WHERE swimmer_id = ? AND event_course IS NOT NULL ORDER BY event_course",
        (swimmer_id,),
    ).fetchall()
    return [row["event_course"] for row in rows]


def fetch_swimmer_available_seasons(connection: sqlite3.Connection, swimmer_id: int) -> list[int]:
    rows = connection.execute(
        "SELECT DISTINCT season_id FROM results WHERE swimmer_id = ? AND season_id IS NOT NULL ORDER BY season_id DESC",
        (swimmer_id,),
    ).fetchall()
    return [row["season_id"] for row in rows]


def fetch_available_season_ids(connection: sqlite3.Connection) -> list[int]:
    rows = connection.execute(
        "SELECT DISTINCT season_id FROM results WHERE season_id IS NOT NULL ORDER BY season_id DESC"
    ).fetchall()
    return [row["season_id"] for row in rows]
