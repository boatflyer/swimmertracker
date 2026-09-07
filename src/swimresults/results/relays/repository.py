from __future__ import annotations
import sqlite3
from typing import Any
from swimresults.shared.championship_calendar import AgeGroupContext, age_filter_sql
from swimresults.shared.roster_scope import active_swimmer_filter_sql
from swimresults.shared.season import course_type


def fetch_relay_rows(
    connection: sqlite3.Connection,
    *,
    season_id: int,
    gender: str,
    age_group: str,
    distance: int,
    course_aliases: tuple[str, ...],
    age_contexts: tuple[AgeGroupContext, ...] = (),
) -> list[dict[str, Any]]:
    course_placeholders = ", ".join("?" for _ in course_aliases)
    params: list[Any] = [season_id, gender, *course_aliases, distance]
    active_sql, active_params = active_swimmer_filter_sql(
        connection,
        "s.swimmer_id",
        season_id=season_id,
        course_type=course_type(course_aliases[0]),
    )
    has_profiles = (
        connection.execute(
            """
        SELECT 1 FROM sqlite_temp_master
        WHERE name = 'swimmer_identity_profiles' AND type IN ('table', 'view')
        UNION ALL
        SELECT 1 FROM sqlite_master
        WHERE name = 'swimmer_identity_profiles' AND type IN ('table', 'view')
        LIMIT 1
        """
        ).fetchone()
        is not None
    )
    identity_join = (
        "LEFT JOIN swimmer_identity_profiles p ON p.swimmer_id = s.swimmer_id"
        if has_profiles
        else ""
    )
    birth_column = "p.birth_date" if has_profiles else "NULL"
    query = f"""
        SELECT
            s.swimmer_id,
            s.name,
            s.swimmer_age,
            {birth_column} AS _birth_date,
            r.event_stroke,
            r.time_seconds,
            r.time_text,
            m.meet_name,
            m.meet_date
        FROM swimmers s
        JOIN results r ON r.swimmer_id = s.swimmer_id
        {identity_join}
        LEFT JOIN swimmer_meets m ON m.swimmer_id = r.swimmer_id AND m.meet_id = r.meet_id
        WHERE r.season_id = ?
          AND s.gender = ?
          AND s.last_error IS NULL
          AND r.event_course IN ({course_placeholders})
          AND COALESCE(r.num_legs, 1) = 1
          AND r.event_stroke IN ('1', '2', '3', '4')
          AND CAST(r.event_distance AS INTEGER) = ?
          AND r.time_seconds IS NOT NULL
          AND {active_sql}
    """
    if age_contexts:
        age_sql, age_params = age_filter_sql(
            age_contexts,
            birth_date_column=birth_column,
            imported_age_column="s.swimmer_age",
        )
        query += f" AND {age_sql}"
        params.extend(active_params)
        params.extend(age_params)
    else:
        params.extend(active_params)

    query += """
        ORDER BY
            s.swimmer_id ASC,
            r.event_stroke ASC,
            r.time_seconds ASC,
            m.meet_date DESC
    """
    return [dict(row) for row in connection.execute(query, tuple(params)).fetchall()]
