from __future__ import annotations
import sqlite3
from typing import Any
from swimresults.shared.championship_calendar import AgeGroupContext, age_filter_sql
from swimresults.shared.roster_scope import selected_roster_filter_sql
from datetime import date
from swimresults.shared.season import current_course_season
from swimresults.shared.result_flags import eligible_result_sql
from swimresults.shared.result_origin import manual_result_sql, official_result_sql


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
        WITH ranked_manual AS (
            SELECT r.*,
                ROW_NUMBER() OVER (
                    PARTITION BY r.swimmer_id, r.event_course,
                                 r.event_distance, r.event_stroke
                    ORDER BY r.season_id DESC, r.updated_at DESC
                ) AS manual_rank
            FROM results r
            WHERE {manual_result_sql('r.origin')}
        ), active_manual AS (
            SELECT manual.*
            FROM ranked_manual manual
            WHERE manual.manual_rank = 1
              AND NOT EXISTS (
                  SELECT 1
                  FROM results official
                  WHERE official.swimmer_id = manual.swimmer_id
                    AND {official_result_sql('official.origin')}
                    AND official.season_id >= manual.season_id
                    AND CASE WHEN official.event_course = 'M' THEN 'S'
                             ELSE official.event_course END = manual.event_course
                    AND official.event_distance = manual.event_distance
                    AND official.event_stroke = manual.event_stroke
                    AND official.time_seconds > 0
                    AND official.time_seconds <= manual.time_seconds
                    AND {eligible_result_sql('official.flags')}
              )
        ), performances AS (
            SELECT
                r.swimmer_id,
                r.event_stroke,
                CASE WHEN r.event_course = 'M' THEN 'S' ELSE r.event_course END AS event_course,
                r.event_distance,
                r.num_legs,
                r.time_seconds,
                r.time_text,
                COALESCE(mc.meet_name, m.meet_name) AS meet_name,
                m.meet_date,
                r.meet_id,
                0 AS is_manual_pb
            FROM results r
            LEFT JOIN swimmer_meets m
              ON m.swimmer_id = r.swimmer_id AND m.meet_id = r.meet_id
            LEFT JOIN meet_display_contexts mc ON mc.meet_id = r.meet_id AND mc.source_url = r.source_url
            WHERE {eligible_result_sql('r.flags')}
              AND {official_result_sql('r.origin')}
            UNION ALL
            SELECT
                manual.swimmer_id,
                manual.event_stroke,
                manual.event_course,
                manual.event_distance,
                manual.num_legs,
                manual.time_seconds,
                manual.time_text,
                NULL AS meet_name,
                NULL AS meet_date,
                NULL AS meet_id,
                1 AS is_manual_pb
            FROM active_manual manual
        )
        SELECT
            ROW_NUMBER() OVER (PARTITION BY s.swimmer_id, performance.event_stroke
                ORDER BY performance.time_seconds, performance.is_manual_pb,
                         performance.meet_date DESC, performance.meet_id,
                         performance.time_text) AS performance_rank,
            s.swimmer_id,
            s.name,
            s.swimmer_age,
            {birth_column} AS _birth_date,
            performance.event_stroke,
            performance.time_seconds,
            performance.time_text,
            performance.meet_name,
            performance.meet_date,
            performance.is_manual_pb
        FROM swimmers s
        JOIN performances performance ON performance.swimmer_id = s.swimmer_id
        {identity_join}
        WHERE s.gender = ?
          AND s.last_error IS NULL
          AND performance.event_course IN ({course_placeholders})
          AND COALESCE(performance.num_legs, 1) = 1
          AND performance.event_stroke IN ('1', '2', '3', '4')
          AND CAST(performance.event_distance AS INTEGER) = ?
          AND performance.time_seconds > 0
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
