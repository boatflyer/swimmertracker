from __future__ import annotations

import sqlite3
from typing import Any

from swimresults.shared.roster_scope import active_swimmer_filter_sql
from swimresults.shared.season import meet_course_type_for_date_sql


def fetch_export_tab_specs(
    connection: sqlite3.Connection,
    *,
    season_id: int,
    course_type: str,
    course_aliases: tuple[str, ...],
) -> list[dict[str, Any]]:
    placeholders = ", ".join("?" for _ in course_aliases)
    active_sql, active_params = active_swimmer_filter_sql(
        connection,
        "s.swimmer_id",
        season_id=season_id,
        course_type=course_type,
    )
    rows = connection.execute(
        f"""
        SELECT DISTINCT s.swimmer_id, s.gender, s.swimmer_age, p.birth_date AS _birth_date
        FROM results r
        JOIN swimmers s ON s.swimmer_id = r.swimmer_id
        LEFT JOIN swimmer_identity_profiles p ON p.swimmer_id = s.swimmer_id
        LEFT JOIN swimmer_meets m ON m.swimmer_id = r.swimmer_id AND m.meet_id = r.meet_id
        WHERE r.season_id = ?
          AND r.event_course IN ({placeholders})
          AND ({meet_course_type_for_date_sql("m.meet_date", "r.event_course")}) = ?
          AND r.time_seconds IS NOT NULL
          AND r.time_seconds > 0
          AND s.gender IN ('M', 'F')
          AND s.last_error IS NULL
          AND {active_sql}
        ORDER BY
          s.swimmer_age ASC,
          CASE s.gender WHEN 'M' THEN 0 ELSE 1 END
        """,
        (season_id, *course_aliases, course_type, *active_params),
    ).fetchall()
    return [dict(row) for row in rows]
