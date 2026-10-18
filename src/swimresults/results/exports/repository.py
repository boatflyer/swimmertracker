from __future__ import annotations
from swimresults.shared.season_age_scope import assignment_sql

import sqlite3
from typing import Any

from swimresults.shared.roster_scope import active_swimmer_filter_sql


def fetch_export_tab_specs(
    connection: sqlite3.Connection,
    *,
    season_id: int,
    course_type: str,
) -> list[dict[str, Any]]:
    active_sql, active_params = active_swimmer_filter_sql(
        connection,
        "s.swimmer_id",
        season_id=season_id,
        course_type=course_type,
    )
    rows = connection.execute(
        f"""
        SELECT DISTINCT s.swimmer_id, s.name, s.gender,
            s.swimmer_age AS current_swimmer_age, p.birth_date AS _birth_date,
            {assignment_sql("s.swimmer_id", season_id, course_type)} AS _season_assignment
        FROM swimmers s
        LEFT JOIN swimmer_identity_profiles p ON p.swimmer_id = s.swimmer_id
        WHERE s.gender IN ('M', 'F')
          AND s.last_error IS NULL
          AND {active_sql}
        ORDER BY
          s.swimmer_age ASC,
          CASE s.gender WHEN 'M' THEN 0 ELSE 1 END
        """,
        tuple(active_params),
    ).fetchall()
    return [dict(row) for row in rows]
