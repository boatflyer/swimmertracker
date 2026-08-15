from __future__ import annotations

import sqlite3

from shared.championship_calendar import AgeGroupContext, age_filter_sql, contexts_for_age_groups
from shared.roster_scope import active_swimmer_filter_sql
from shared.season import meet_course_type_for_date_sql


def fetch_spreadsheet_season_courses(connection: sqlite3.Connection) -> list[dict[str, object]]:
    active_sql, active_params = active_swimmer_filter_sql(connection, "s.swimmer_id")
    result_season_type_sql = meet_course_type_for_date_sql("m.meet_date", "r.event_course")
    result_course_type_sql = "CASE WHEN r.event_course = 'L' THEN 'long' ELSE 'short' END"
    planned_season_type_sql = meet_course_type_for_date_sql("m.start_date", "m.course")
    planned_course_type_sql = "CASE WHEN m.course = 'L' THEN 'long' ELSE 'short' END"
    rows = connection.execute(
        f"""
        SELECT DISTINCT season_id, course_code
        FROM (
            SELECT
                r.season_id,
                CASE WHEN r.event_course IN ('M', 'S') THEN 'S' ELSE r.event_course END AS course_code
            FROM results r
            JOIN swimmers s ON s.swimmer_id = r.swimmer_id
            LEFT JOIN swimmer_meets m ON m.swimmer_id = r.swimmer_id AND m.meet_id = r.meet_id
            WHERE r.season_id IS NOT NULL
              AND r.event_course IN ('Y', 'M', 'S', 'L')
              AND s.last_error IS NULL
              AND {active_sql}
              AND ({result_season_type_sql}) = ({result_course_type_sql})
            UNION
            SELECT
                m.season_id,
                CASE WHEN m.course IN ('M', 'S') THEN 'S' ELSE m.course END AS course_code
            FROM planned_meets m
            WHERE m.season_id IS NOT NULL
              AND m.course IN ('Y', 'M', 'S', 'L')
              AND m.status != 'cancelled'
              AND ({planned_season_type_sql}) = ({planned_course_type_sql})
            UNION
            SELECT
                roster.season_id,
                CASE roster.course_type WHEN 'short' THEN 'Y' WHEN 'long' THEN 'L' END AS course_code
            FROM team_rosters roster
            WHERE roster.roster_kind = 'seasonal'
              AND roster.season_id IS NOT NULL
              AND roster.course_type IN ('short', 'long')
        ) available
        WHERE course_code IN ('Y', 'S', 'L')
        ORDER BY season_id DESC,
                 CASE WHEN course_code IN ('Y', 'S') THEN 0 ELSE 1 END,
                 CASE course_code WHEN 'Y' THEN 0 WHEN 'S' THEN 1 ELSE 2 END
        """,
        tuple(active_params),
    ).fetchall()
    return [dict(row) for row in rows]


def fetch_spreadsheet_rows(
    connection: sqlite3.Connection,
    *,
    season_id: int,
    course_type: str,
    gender: str,
    age_groups: tuple[str, ...],
    course_aliases: tuple[str, ...],
    age_contexts: tuple[AgeGroupContext, ...] = (),
) -> list[dict[str, object]]:
    course_placeholders = ", ".join("?" for _ in course_aliases)
    params: list[object] = [season_id, gender, *course_aliases]
    active_sql, active_params = active_swimmer_filter_sql(
        connection,
        "s.swimmer_id",
        season_id=season_id,
        course_type=course_type,
    )
    query = f"""
        SELECT
            s.name,
            s.gender,
            s.swimmer_age AS current_swimmer_age,
            p.birth_date AS _birth_date,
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
            m.meet_date,
            l.planned_meet_id
        FROM results r
        JOIN swimmers s ON s.swimmer_id = r.swimmer_id
        LEFT JOIN swimmer_identity_profiles p ON p.swimmer_id = r.swimmer_id
        LEFT JOIN swimmer_meets m ON m.swimmer_id = r.swimmer_id AND m.meet_id = r.meet_id
        LEFT JOIN planned_meet_result_links l
          ON l.imported_meet_id = r.meet_id
         AND l.source_file = r.source_url
        WHERE r.season_id = ?
          AND s.gender = ?
          AND s.last_error IS NULL
          AND r.event_course IN ({course_placeholders})
          AND ({meet_course_type_for_date_sql('m.meet_date', 'r.event_course')}) = ?
          AND {active_sql}
    """
    params.append(course_type)
    selected_contexts = age_contexts or (contexts_for_age_groups(age_groups) if age_groups else ())
    if selected_contexts:
        age_sql, age_params = age_filter_sql(selected_contexts)
        query += f" AND {age_sql}"
        params.extend(active_params)
        params.extend(age_params)
    else:
        params.extend(active_params)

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


def fetch_spreadsheet_meet_eligibilities(
    connection: sqlite3.Connection,
    *,
    season_id: int,
    course_type: str,
    gender: str,
    course_aliases: tuple[str, ...],
) -> list[dict[str, object]]:
    course_placeholders = ", ".join("?" for _ in course_aliases)
    query = f"""
        SELECT DISTINCT meet_id, meet_name, meet_date, planned_meet_id, event_age
        FROM (
            SELECT
                r.meet_id,
                m.meet_name,
                m.meet_date,
                l.planned_meet_id,
                r.event_age
            FROM results r
            JOIN swimmers s ON s.swimmer_id = r.swimmer_id
            LEFT JOIN swimmer_meets m ON m.swimmer_id = r.swimmer_id AND m.meet_id = r.meet_id
            LEFT JOIN planned_meet_result_links l
              ON l.imported_meet_id = r.meet_id
             AND l.source_file = r.source_url
            WHERE r.season_id = ?
              AND s.gender = ?
              AND r.event_course IN ({course_placeholders})
              AND ({meet_course_type_for_date_sql('m.meet_date', 'r.event_course')}) = ?
              AND r.event_age IS NOT NULL
              AND trim(r.event_age) != ''
            UNION
            SELECT
                r.meet_id,
                m.meet_name,
                m.meet_date,
                l.planned_meet_id,
                eligibility.low_age || '-' || eligibility.high_age AS event_age
            FROM imported_meet_event_eligibility eligibility
            JOIN results r
              ON r.meet_id = eligibility.meet_id
             AND r.source_url = eligibility.source_file
            LEFT JOIN swimmer_meets m ON m.swimmer_id = r.swimmer_id AND m.meet_id = r.meet_id
            LEFT JOIN planned_meet_result_links l
              ON l.imported_meet_id = r.meet_id
             AND l.source_file = r.source_url
            WHERE r.season_id = ?
              AND eligibility.gender = ?
              AND r.event_course IN ({course_placeholders})
              AND ({meet_course_type_for_date_sql('m.meet_date', 'r.event_course')}) = ?
        ) eligibility_rows
        ORDER BY meet_date, meet_id, event_age
    """
    params = (
        season_id,
        gender,
        *course_aliases,
        course_type,
        season_id,
        gender,
        *course_aliases,
        course_type,
    )
    rows = connection.execute(query, params).fetchall()
    return [dict(row) for row in rows]


def fetch_previous_best_rows(
    connection: sqlite3.Connection,
    *,
    season_id: int,
    course_type: str,
    gender: str,
    age_groups: tuple[str, ...],
    course_aliases: tuple[str, ...],
    age_contexts: tuple[AgeGroupContext, ...] = (),
) -> list[dict[str, object]]:
    course_placeholders = ", ".join("?" for _ in course_aliases)
    params: list[object] = [season_id - 1, gender, *course_aliases]
    active_sql, active_params = active_swimmer_filter_sql(
        connection,
        "s.swimmer_id",
        season_id=season_id,
        course_type=course_type,
    )
    selected_contexts = age_contexts or (contexts_for_age_groups(age_groups) if age_groups else ())
    age_sql = ""
    age_params: list[object] = []
    if selected_contexts:
        age_sql, age_params = age_filter_sql(selected_contexts)
        age_sql = f" AND {age_sql}"
    rows = connection.execute(
        f"""
        WITH ranked AS (
            SELECT
                s.name,
                s.gender,
                s.swimmer_age AS current_swimmer_age,
                p.birth_date AS _birth_date,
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
                m.meet_date,
                ROW_NUMBER() OVER (
                    PARTITION BY r.swimmer_id, r.event_distance, r.event_stroke
                    ORDER BY r.time_seconds ASC, r.meet_id ASC, r.round_name ASC
                ) AS result_rank
            FROM results r
            JOIN swimmers s ON s.swimmer_id = r.swimmer_id
            LEFT JOIN swimmer_identity_profiles p ON p.swimmer_id = r.swimmer_id
            LEFT JOIN swimmer_meets m ON m.swimmer_id = r.swimmer_id AND m.meet_id = r.meet_id
            WHERE r.season_id = ?
              AND s.gender = ?
              AND s.last_error IS NULL
              AND r.event_course IN ({course_placeholders})
              AND ({meet_course_type_for_date_sql('m.meet_date', 'r.event_course')}) = ?
              AND r.time_seconds IS NOT NULL
              AND r.time_seconds > 0
              AND {active_sql}
              {age_sql}
        )
        SELECT * FROM ranked
        WHERE result_rank = 1
        ORDER BY swimmer_id, event_distance, event_stroke
        """,
        tuple((*params, course_type, *active_params, *age_params)),
    ).fetchall()
    return [dict(row) for row in rows]


def fetch_spreadsheet_roster_rows(
    connection: sqlite3.Connection,
    *,
    season_id: int,
    course_type: str,
    gender: str,
    age_groups: tuple[str, ...],
    age_contexts: tuple[AgeGroupContext, ...] = (),
) -> list[dict[str, object]]:
    params: list[object] = [gender]
    active_sql, active_params = active_swimmer_filter_sql(
        connection,
        "swimmers.swimmer_id",
        season_id=season_id,
        course_type=course_type,
    )
    selected_contexts = age_contexts or (contexts_for_age_groups(age_groups) if age_groups else ())
    query = f"""
        SELECT swimmers.swimmer_id, swimmers.name, swimmers.gender,
               swimmers.swimmer_age AS current_swimmer_age,
               p.birth_date AS _birth_date
        FROM swimmers
        LEFT JOIN swimmer_identity_profiles p ON p.swimmer_id = swimmers.swimmer_id
        WHERE swimmers.gender = ?
          AND swimmers.last_error IS NULL
          AND {active_sql}
    """
    params.extend(active_params)
    if selected_contexts:
        age_sql, age_params = age_filter_sql(
            selected_contexts,
            birth_date_column="p.birth_date",
            imported_age_column="swimmers.swimmer_age",
        )
        query += f" AND {age_sql}"
        params.extend(age_params)
    query += " ORDER BY swimmers.name COLLATE NOCASE"
    return [dict(row) for row in connection.execute(query, tuple(params)).fetchall()]


def fetch_spreadsheet_planned_meets(
    connection: sqlite3.Connection,
    *,
    season_id: int,
    course_type: str,
    course_aliases: tuple[str, ...],
) -> list[dict[str, object]]:
    placeholders = ", ".join("?" for _ in course_aliases)
    rows = connection.execute(
        f"""
        SELECT planned_meet_id, name AS meet_name, start_date AS meet_date, end_date, venue, course, status
        FROM planned_meets
        WHERE season_id = ?
          AND course IN ({placeholders})
          AND ({meet_course_type_for_date_sql('start_date', 'course')}) = ?
          AND status != 'cancelled'
        ORDER BY start_date, name COLLATE NOCASE
        """,
        (season_id, *course_aliases, course_type),
    ).fetchall()
    return [dict(row) for row in rows]


def fetch_spreadsheet_planned_entries(
    connection: sqlite3.Connection,
    *,
    planned_meet_ids: tuple[int, ...],
) -> list[dict[str, object]]:
    if not planned_meet_ids:
        return []
    placeholders = ", ".join("?" for _ in planned_meet_ids)
    rows = connection.execute(
        f"""
        SELECT planned_meet_id, swimmer_id, event_key, entry_status
        FROM planned_meet_entries
        WHERE planned_meet_id IN ({placeholders})
          AND entry_status = 'entered'
          AND NOT EXISTS (
              SELECT 1
              FROM team_roster_members archive_member
              JOIN team_rosters archive_roster
                ON archive_roster.team_roster_id = archive_member.team_roster_id
              WHERE archive_roster.roster_kind = 'archive'
                AND archive_member.swimmer_id = planned_meet_entries.swimmer_id
          )
        ORDER BY planned_meet_id, swimmer_id, event_key
        """,
        planned_meet_ids,
    ).fetchall()
    return [dict(row) for row in rows]
