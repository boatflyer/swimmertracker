from __future__ import annotations

import sqlite3


def _age_group_bounds(age_group: str) -> tuple[int | None, int | None]:
    normalized = (age_group or "").strip()
    if normalized == "10 & under":
        return None, 10
    if normalized == "11-12":
        return 11, 12
    if normalized == "13-14":
        return 13, 14
    if normalized == "15-16":
        return 15, 16
    if normalized == "17-18":
        return 17, None
    return None, None


def fetch_spreadsheet_rows(
    connection: sqlite3.Connection,
    *,
    season_id: int,
    gender: str,
    age_group: str,
) -> list[dict[str, object]]:
    params: list[object] = [season_id, gender]
    age_min, age_max = _age_group_bounds(age_group)

    query = """
        SELECT
            s.name,
            s.gender,
            s.swimmer_age AS current_swimmer_age,
            s.last_error,
            r.swimmer_id,
            r.season_id,
            r.swimmer_age,
            r.event_age,
            r.time_text,
            r.time_seconds,
            r.event_distance,
            r.event_stroke,
            r.event_course,
            r.event_name,
            r.meet_id,
            m.meet_name,
            m.meet_date
        FROM results r
        JOIN swimmers s ON s.swimmer_id = r.swimmer_id
        LEFT JOIN swimmer_meets m ON m.swimmer_id = r.swimmer_id AND m.meet_id = r.meet_id
        WHERE r.season_id = ?
          AND s.gender = ?
          AND s.last_error IS NULL
          AND s.swimmer_age IS NOT NULL
    """

    if age_min is not None and age_max is not None:
        query += " AND s.swimmer_age BETWEEN ? AND ?"
        params.extend([age_min, age_max])
    elif age_min is not None:
        query += " AND s.swimmer_age >= ?"
        params.append(age_min)
    elif age_max is not None:
        query += " AND s.swimmer_age <= ?"
        params.append(age_max)

    query += """
        ORDER BY
            r.swimmer_id ASC,
            m.meet_date ASC,
            m.meet_id ASC,
            r.time_seconds ASC
    """

    return [
        dict(row)
        for row in connection.execute(query, tuple(params)).fetchall()
    ]