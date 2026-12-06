from __future__ import annotations

import sqlite3

from typing import Any


from swimresults.shared.championship_calendar import AgeGroupContext
from swimresults.shared.season_age_scope import assignment_sql, assignment_filter_sql

from swimresults.shared.roster_scope import (
    active_swimmer_filter_sql,
    selected_roster_filter_sql,
)

from swimresults.shared.season import meet_course_type_for_date_sql
from swimresults.results.personal_bests.repository import (
    fetch_active_manual_result_rows,
)
from swimresults.shared.result_flags import eligible_result_sql
from swimresults.shared.result_origin import manual_result_sql, official_result_sql


def fetch_swimmer_summary_rows(
    connection: sqlite3.Connection,
    *,
    search: str = "",
    gender: str = "",
    age_contexts: tuple[AgeGroupContext, ...] = (),
    age_groups: tuple[str, ...] = (),
    season_id: int | None = None,
    course_type: str | None = None,
    meet_ids: tuple[int, ...] = (),
) -> list[dict[str, Any]]:
    clauses = ["(? = '' OR s.name LIKE ?)", "(? = '' OR s.gender = ?)"]
    meet_placeholders = ", ".join("?" for _ in meet_ids)
    result_meet_sql = f" AND r.meet_id IN ({meet_placeholders})" if meet_ids else ""
    params: list[object] = [
        search.strip(),
        f"%{search.strip()}%",
        gender,
        gender,
    ]
    active_sql, active_params = selected_roster_filter_sql(
        connection, "s.swimmer_id", season_id=season_id, course_type=course_type
    )
    clauses.append(active_sql)
    params.extend(active_params)
    if age_groups or age_contexts:
        age_sql, age_params = assignment_filter_sql("s.swimmer_id", season_id, course_type,
                                                  age_groups or tuple(context.age_group for context in age_contexts))
        clauses.append(age_sql)
        params.extend(age_params)
    if meet_ids:
        clauses.append(
            f"EXISTS (SELECT 1 FROM swimmer_meets participation "
            f"WHERE participation.swimmer_id = s.swimmer_id "
            f"AND participation.meet_id IN ({meet_placeholders}))"
        )
        params.extend(meet_ids)
    params.extend((*meet_ids, season_id, course_type))
    query = f"""
        WITH selected_swimmers AS MATERIALIZED (
            SELECT s.swimmer_id
            FROM swimmers s
            LEFT JOIN swimmer_identity_profiles p ON p.swimmer_id = s.swimmer_id
            WHERE {" AND ".join(clauses)}
        ), selected_results AS (
            SELECT r.swimmer_id, r.meet_id, r.event_id, r.event_course
            FROM results r
            WHERE r.swimmer_id IN (SELECT swimmer_id FROM selected_swimmers)
              AND {eligible_result_sql('r.flags')}
              AND {official_result_sql('r.origin')}
              {result_meet_sql}
        ), selected_meets AS MATERIALIZED (
            SELECT swimmer_id, meet_id, meet_date
            FROM swimmer_meets
            WHERE swimmer_id IN (SELECT swimmer_id FROM selected_swimmers)
        ), result_summary AS (
            SELECT
                r.swimmer_id,
                COUNT(r.event_id) AS result_count,
                COUNT(DISTINCT r.event_id) AS event_count,
                COUNT(DISTINCT r.meet_id) AS meet_count,
                MAX(m.meet_date) AS latest_meet_date,
                GROUP_CONCAT(DISTINCT r.event_course) AS courses
            FROM selected_results r
            LEFT JOIN selected_meets m ON m.swimmer_id = r.swimmer_id AND m.meet_id = r.meet_id
            GROUP BY r.swimmer_id
        ), swimmer_summary AS (
            SELECT
                s.swimmer_id,
                s.name,
                s.gender,
                s.swimmer_age,
                {assignment_sql("s.swimmer_id", season_id, course_type)} AS _season_assignment,
                p.birth_date AS _birth_date,
                (SELECT member.eligibility_age FROM team_roster_members member
                    JOIN team_rosters roster ON roster.team_roster_id = member.team_roster_id
                    WHERE member.swimmer_id = s.swimmer_id AND roster.roster_kind = 'seasonal'
                      AND roster.season_id = ? AND roster.course_type = ?) AS _eligibility_age,
                s.last_synced_at,
                s.last_error,
                COALESCE(r.result_count, 0) AS result_count,
                COALESCE(r.event_count, 0) AS event_count,
                COALESCE(r.meet_count, 0) AS meet_count,
                r.latest_meet_date,
                r.courses
            FROM swimmers s
            LEFT JOIN swimmer_identity_profiles p ON p.swimmer_id = s.swimmer_id
            LEFT JOIN result_summary r ON r.swimmer_id = s.swimmer_id
            WHERE s.swimmer_id IN (SELECT swimmer_id FROM selected_swimmers)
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
    rows = connection.execute(query, tuple(params)).fetchall()
    return [dict(row) for row in rows]


def fetch_swimmer_detail_swimmer_row(
    connection: sqlite3.Connection,
    swimmer_id: int,
    *,
    season_id: int | None = None,
    course_type: str | None = None,
    meet_ids: tuple[int, ...] = (),
) -> dict[str, Any] | None:
    active_sql, active_params = selected_roster_filter_sql(
        connection,
        "s.swimmer_id",
        season_id=season_id,
        course_type=course_type,
    )
    meet_placeholders = ", ".join("?" for _ in meet_ids)
    result_meet_sql = f" AND r.meet_id IN ({meet_placeholders})" if meet_ids else ""
    row = connection.execute(
        f"""
        SELECT
            s.swimmer_id,
            s.name,
            s.gender,
            s.swimmer_age,
            {assignment_sql("s.swimmer_id", season_id, course_type)} AS _season_assignment,
            p.birth_date AS _birth_date,
                (SELECT member.eligibility_age FROM team_roster_members member
                    JOIN team_rosters roster ON roster.team_roster_id = member.team_roster_id
                    WHERE member.swimmer_id = s.swimmer_id AND roster.roster_kind = 'seasonal'
                      AND roster.season_id = ? AND roster.course_type = ?) AS _eligibility_age,
            s.last_synced_at,
            s.last_error,
            COUNT(r.event_id) AS result_count,
            COUNT(DISTINCT r.event_id) AS event_count,
            COUNT(DISTINCT r.meet_id) AS meet_count
        FROM swimmers s
        LEFT JOIN swimmer_identity_profiles p ON p.swimmer_id = s.swimmer_id
        LEFT JOIN results r ON r.swimmer_id = s.swimmer_id AND r.swimmer_id = ?
          AND {eligible_result_sql('r.flags')}
          AND {official_result_sql('r.origin')}
          {result_meet_sql}
        WHERE s.swimmer_id = ?
          AND {active_sql}
        GROUP BY s.swimmer_id, s.name, s.gender, s.swimmer_age, p.birth_date, s.last_synced_at, s.last_error
        """,
        (
            season_id,
            course_type,
            swimmer_id,
            *meet_ids,
            swimmer_id,
            *active_params,
        ),
    ).fetchone()
    return dict(row) if row else None


def fetch_swimmer_detail_results(
    connection: sqlite3.Connection,
    swimmer_id: int,
    *,
    event_search: str = "",
    season_id: str = "",
    course_type: str = "",
    meet_ids: tuple[int, ...] = (),
    pb_only: bool = False,
) -> list[dict[str, Any]]:
    clauses = [
        "r.swimmer_id = ?1",
        "(? = '' OR r.event_name LIKE ?)",
        eligible_result_sql("r.flags"),
        official_result_sql("r.origin"),
    ]
    params: list[object] = [
        swimmer_id,
        event_search.strip(),
        f"%{event_search.strip()}%",
    ]
    if season_id:
        clauses.append("CAST(r.season_id AS TEXT) = ?")
        params.append(season_id)
    if course_type in {"short", "long"}:
        clauses.append(
            f"({meet_course_type_for_date_sql('m.meet_date', 'r.event_course')}) = ?"
        )
        params.append(course_type)
    if meet_ids:
        placeholders = ", ".join("?" for _ in meet_ids)
        clauses.append(f"r.meet_id IN ({placeholders})")
        params.extend(meet_ids)

    personal_best_column = """
            , MIN(CASE WHEN r.time_seconds > 0 THEN r.time_seconds END) OVER (
                PARTITION BY r.event_name, COALESCE(r.event_course, '')
            ) AS personal_best_seconds
    """ if pb_only else ""
    personal_best_filter = "WHERE time_seconds = personal_best_seconds" if pb_only else ""
    query = f"""
        WITH filtered_results AS (
          SELECT
            r.meet_id,
            r.season_id,
            r.swimmer_age,
            s.swimmer_age AS current_swimmer_age,
            p.birth_date AS _birth_date,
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
            COALESCE(mc.meet_name, m.meet_name) AS meet_name,
            m.meet_name AS source_meet_name,
            m.meet_date,
            0 AS is_manual_pb
            {personal_best_column}
        FROM results r
        JOIN swimmers s ON s.swimmer_id = r.swimmer_id
        LEFT JOIN swimmer_identity_profiles p ON p.swimmer_id = r.swimmer_id
        LEFT JOIN (SELECT * FROM swimmer_meets WHERE swimmer_id = ?1) m
          ON m.swimmer_id = r.swimmer_id AND m.meet_id = r.meet_id
        LEFT JOIN meet_display_contexts mc ON mc.meet_id = r.meet_id AND mc.source_url = r.source_url
        WHERE {" AND ".join(clauses)}
        )
        SELECT *
        FROM filtered_results
        {personal_best_filter}
        ORDER BY
            CASE
                WHEN meet_date IS NULL THEN 1
                ELSE 0
            END,
            meet_date DESC,
            event_name ASC,
            time_seconds ASC
    """
    rows = connection.execute(query, tuple(params)).fetchall()
    official_rows = [dict(row) for row in rows]
    if not pb_only or meet_ids:
        return official_rows
    manual_rows = fetch_active_manual_result_rows(
        connection,
        swimmer_id,
        event_search=event_search,
        season_id=season_id,
        course_type=course_type,
    )
    candidates = [*official_rows, *manual_rows]
    best_seconds: dict[tuple[object, ...], float] = {}
    for row in candidates:
        seconds = row.get("time_seconds")
        if seconds in (None, ""):
            continue
        key = (
            {"M": "S"}.get(str(row.get("event_course") or ""), row.get("event_course")),
            row.get("event_distance"),
            row.get("event_stroke"),
            row.get("num_legs") or 1,
        )
        numeric = float(seconds)
        best_seconds[key] = min(numeric, best_seconds.get(key, numeric))
    official_best_keys = {
        (
            {"M": "S"}.get(str(row.get("event_course") or ""), row.get("event_course")),
            row.get("event_distance"),
            row.get("event_stroke"),
            row.get("num_legs") or 1,
        )
        for row in official_rows
        if row.get("time_seconds") not in (None, "")
        and float(row["time_seconds"])
        == best_seconds.get(
            (
                {"M": "S"}.get(str(row.get("event_course") or ""), row.get("event_course")),
                row.get("event_distance"),
                row.get("event_stroke"),
                row.get("num_legs") or 1,
            )
        )
    }
    selected: list[dict[str, Any]] = []
    for row in candidates:
        seconds = row.get("time_seconds")
        if seconds in (None, ""):
            continue
        key = (
            {"M": "S"}.get(str(row.get("event_course") or ""), row.get("event_course")),
            row.get("event_distance"),
            row.get("event_stroke"),
            row.get("num_legs") or 1,
        )
        if float(seconds) != best_seconds.get(key):
            continue
        if row.get("is_manual_pb") and key in official_best_keys:
            continue
        selected.append(row)
    return sorted(
        selected,
        key=lambda row: (
            row.get("meet_date") is None,
            str(row.get("meet_date") or ""),
            str(row.get("event_name") or ""),
        ),
        reverse=True,
    )


def fetch_swimmer_result_seasons(
    connection: sqlite3.Connection, swimmer_id: int
) -> list[dict[str, Any]]:
    result_course_type_sql = meet_course_type_for_date_sql(
        "m.meet_date", "r.event_course"
    )
    rows = connection.execute(
        f"""
        SELECT season_id, course_type
        FROM (
            SELECT DISTINCT
                r.season_id,
                {result_course_type_sql} AS course_type
            FROM results r
            LEFT JOIN (SELECT * FROM swimmer_meets WHERE swimmer_id = ?1) m
              ON m.swimmer_id = r.swimmer_id AND m.meet_id = r.meet_id
            WHERE r.swimmer_id = ?1
              AND r.season_id IS NOT NULL
              AND r.event_course IS NOT NULL
              AND {eligible_result_sql('r.flags')}
              AND {official_result_sql('r.origin')}
            UNION
            SELECT DISTINCT
                manual.season_id,
                CASE WHEN manual.event_course = 'L' THEN 'long' ELSE 'short' END
            FROM results manual
            WHERE manual.swimmer_id = ?1
              AND {manual_result_sql('manual.origin')}
            UNION
            SELECT roster.season_id, roster.course_type
            FROM team_rosters roster
            JOIN team_roster_members member ON member.team_roster_id = roster.team_roster_id
            WHERE member.swimmer_id = ?1
              AND roster.roster_kind = 'seasonal'
              AND roster.season_id IS NOT NULL
              AND roster.course_type IN ('short', 'long')
        )
        ORDER BY season_id DESC, CASE course_type WHEN 'long' THEN 0 ELSE 1 END
        """,
        (swimmer_id,),
    ).fetchall()
    return [
        {"season_id": int(row["season_id"]), "course_type": str(row["course_type"])}
        for row in rows
    ]


def fetch_swimmer_result_meets(
    connection: sqlite3.Connection,
    swimmer_id: int,
    *,
    season_id: str = "",
    course_type: str = "",
) -> list[dict[str, Any]]:
    clauses = [
        "r.swimmer_id = ?1",
        official_result_sql("r.origin"),
        eligible_result_sql("r.flags"),
    ]
    params: list[object] = [swimmer_id]
    if season_id:
        clauses.append("CAST(r.season_id AS TEXT) = ?")
        params.append(season_id)
    if course_type in {"short", "long"}:
        clauses.append(
            f"({meet_course_type_for_date_sql('m.meet_date', 'r.event_course')}) = ?"
        )
        params.append(course_type)

    rows = connection.execute(
        f"""
        SELECT DISTINCT
            r.meet_id,
            COALESCE(mc.meet_name, m.meet_name, 'Unknown meet') AS name,
            m.meet_date AS start_date
        FROM results r
        JOIN swimmers s ON s.swimmer_id = r.swimmer_id
        LEFT JOIN (SELECT * FROM swimmer_meets WHERE swimmer_id = ?1) m
          ON m.swimmer_id = r.swimmer_id AND m.meet_id = r.meet_id
        LEFT JOIN meet_display_contexts mc ON mc.meet_id = r.meet_id AND mc.source_url = r.source_url
        WHERE {" AND ".join(clauses)}
        ORDER BY
            CASE WHEN m.meet_date IS NULL THEN 1 ELSE 0 END,
            m.meet_date DESC,
            name COLLATE NOCASE
        """,
        tuple(params),
    ).fetchall()
    return [dict(row) for row in rows]


def fetch_available_season_ids(connection: sqlite3.Connection) -> list[int]:
    active_sql, active_params = active_swimmer_filter_sql(connection, "s.swimmer_id")
    rows = connection.execute(
        f"""
        SELECT season_id
        FROM (
            SELECT DISTINCT r.season_id
            FROM results r
            JOIN swimmers s ON s.swimmer_id = r.swimmer_id
            WHERE r.season_id IS NOT NULL
              AND {official_result_sql('r.origin')}
              AND {active_sql}
            UNION
            SELECT roster.season_id
            FROM team_rosters roster
            WHERE roster.roster_kind = 'seasonal'
              AND roster.season_id IS NOT NULL
        )
        ORDER BY season_id DESC
        """,
        tuple(active_params),
    ).fetchall()
    return [row["season_id"] for row in rows]
