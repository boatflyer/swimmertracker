from __future__ import annotations

import sqlite3

from shared.time_utils import age_group_bounds as _age_group_bounds



def fetch_spreadsheet_rows(
    connection: sqlite3.Connection,
    *,
    season_id: int,
    gender: str,
    age_groups: tuple[str, ...],
) -> list[dict[str, object]]:
    params: list[object] = [season_id, gender]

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
            r.round_name,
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

    age_clauses: list[str] = []
    for age_group in age_groups:
        age_min, age_max = _age_group_bounds(age_group)
        if age_min is not None and age_max is not None:
            age_clauses.append("s.swimmer_age BETWEEN ? AND ?")
            params.extend([age_min, age_max])
        elif age_min is not None:
            age_clauses.append("s.swimmer_age >= ?")
            params.append(age_min)
        elif age_max is not None:
            age_clauses.append("s.swimmer_age <= ?")
            params.append(age_max)
    if age_clauses:
        query += f" AND ({' OR '.join(age_clauses)})"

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
