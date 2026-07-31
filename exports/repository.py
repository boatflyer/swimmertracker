from __future__ import annotations

import sqlite3
from typing import Any


def fetch_export_tab_specs(
    connection: sqlite3.Connection,
    *,
    season_id: int,
    course_aliases: tuple[str, ...],
) -> list[dict[str, Any]]:
    placeholders = ", ".join("?" for _ in course_aliases)
    rows = connection.execute(
        f"""
        SELECT DISTINCT s.gender, s.swimmer_age
        FROM results r
        JOIN swimmers s ON s.swimmer_id = r.swimmer_id
        WHERE r.season_id = ?
          AND r.event_course IN ({placeholders})
          AND r.time_seconds IS NOT NULL
          AND r.time_seconds > 0
          AND s.gender IN ('M', 'F')
          AND s.swimmer_age IS NOT NULL
          AND s.swimmer_age BETWEEN 1 AND 18
          AND s.last_error IS NULL
        ORDER BY
          CASE s.gender WHEN 'M' THEN 0 ELSE 1 END,
          s.swimmer_age ASC
        """,
        (season_id, *course_aliases),
    ).fetchall()
    return [dict(row) for row in rows]


def fetch_previous_course_season_id(
    connection: sqlite3.Connection,
    *,
    season_id: int,
    course_aliases: tuple[str, ...],
) -> int | None:
    placeholders = ", ".join("?" for _ in course_aliases)
    row = connection.execute(
        f"""
        SELECT MAX(season_id) AS season_id
        FROM results
        WHERE season_id < ?
          AND event_course IN ({placeholders})
          AND time_seconds IS NOT NULL
          AND time_seconds > 0
        """,
        (season_id, *course_aliases),
    ).fetchone()
    if row is None or row["season_id"] is None:
        return None
    return int(row["season_id"])


def fetch_previous_best_rows(
    connection: sqlite3.Connection,
    *,
    previous_season_id: int,
    gender: str,
    swimmer_age: int,
    course_aliases: tuple[str, ...],
) -> list[dict[str, Any]]:
    placeholders = ", ".join("?" for _ in course_aliases)
    rows = connection.execute(
        f"""
        SELECT
          r.swimmer_id,
          s.gender,
          s.swimmer_age AS current_swimmer_age,
          r.swimmer_age,
          r.event_distance,
          r.event_stroke,
          r.event_course,
          r.event_name,
          r.round_name,
          r.time_text,
          r.time_seconds
        FROM results r
        JOIN swimmers s ON s.swimmer_id = r.swimmer_id
        WHERE r.season_id = ?
          AND s.gender = ?
          AND s.swimmer_age = ?
          AND s.swimmer_age BETWEEN 1 AND 18
          AND r.event_course IN ({placeholders})
          AND r.time_seconds IS NOT NULL
          AND r.time_seconds > 0
          AND s.last_error IS NULL
        ORDER BY r.swimmer_id ASC, r.time_seconds ASC
        """,
        (previous_season_id, gender, swimmer_age, *course_aliases),
    ).fetchall()
    return [dict(row) for row in rows]
