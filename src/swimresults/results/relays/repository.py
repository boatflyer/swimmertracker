from __future__ import annotations
import sqlite3
from typing import Any
from swimresults.shared.championship_calendar import AgeGroupContext, age_filter_sql
from swimresults.shared.roster_scope import selected_roster_filter_sql
from datetime import date
from swimresults.shared.season import current_course_season


def fetch_relay_rows(
    connection: sqlite3.Connection,
    *,
    gender: str,
    age_group: str,
    distance: int,
    course_aliases: tuple[str, ...],
    age_contexts: tuple[AgeGroupContext, ...] = (),
) -> list[dict[str, Any]]:
    course_placeholders = ", ".join("?" for _ in course_aliases)
    params: list[Any] = [gender, *course_aliases, distance]
    current = current_course_season(date.today())
    active_sql, active_params = selected_roster_filter_sql(
        connection,
        "s.swimmer_id",
        season_id=current.season_id,
        course_type=current.course_type,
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
            ROW_NUMBER() OVER (PARTITION BY s.swimmer_id, r.event_stroke
                ORDER BY r.time_seconds, m.meet_date DESC, r.meet_id, r.time_text) AS performance_rank,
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
        WHERE s.gender = ?
          AND s.last_error IS NULL
          AND r.event_course IN ({course_placeholders})
          AND COALESCE(r.num_legs, 1) = 1
          AND r.event_stroke IN ('1', '2', '3', '4')
          AND CAST(r.event_distance AS INTEGER) = ?
          AND r.time_seconds > 0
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

    query = f"SELECT * FROM ({query}) WHERE performance_rank = 1 ORDER BY swimmer_id, event_stroke"
    return [dict(row) for row in connection.execute(query, tuple(params)).fetchall()]
