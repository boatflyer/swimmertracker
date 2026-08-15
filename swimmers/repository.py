from __future__ import annotations

import sqlite3
from typing import Any

from imports.repository import upsert_identity_profile
from shared.championship_calendar import AgeGroupContext, age_filter_sql
from shared.roster_scope import active_swimmer_filter_sql
from shared.season import meet_course_type_for_date_sql


def fetch_swimmer_summary_rows(
    connection: sqlite3.Connection,
    *,
    search: str = "",
    gender: str = "",
    age_contexts: tuple[AgeGroupContext, ...] = (),
    season_id: int | None = None,
    course_type: str | None = None,
) -> list[dict[str, Any]]:
    params: list[object] = []
    query = """
        WITH swimmer_summary AS (
            SELECT
                s.swimmer_id,
                s.name,
                s.gender,
                s.swimmer_age,
                p.birth_date AS _birth_date,
                s.last_synced_at,
                s.last_error,
                COUNT(r.event_id) AS result_count,
                COUNT(DISTINCT r.event_id) AS event_count,
                COUNT(DISTINCT r.meet_id) AS meet_count,
                MAX(m.meet_date) AS latest_meet_date,
                GROUP_CONCAT(DISTINCT r.event_course) AS courses
            FROM swimmers s
            LEFT JOIN swimmer_identity_profiles p ON p.swimmer_id = s.swimmer_id
            LEFT JOIN results r ON r.swimmer_id = s.swimmer_id
            LEFT JOIN swimmer_meets m ON m.swimmer_id = r.swimmer_id AND m.meet_id = r.meet_id
            WHERE (? = '' OR s.name LIKE ?)
              AND (? = '' OR s.gender = ?)
            GROUP BY
                s.swimmer_id,
                s.name,
                s.gender,
                s.swimmer_age,
                p.birth_date,
                s.last_synced_at,
                s.last_error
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
    like_search = f"%{search.strip()}%"
    params.extend((search.strip(), like_search, gender, gender))
    active_sql, active_params = active_swimmer_filter_sql(
        connection,
        "s.swimmer_id",
        season_id=season_id,
        course_type=course_type,
    )
    query = query.replace("            GROUP BY", f"            AND {active_sql}\n            GROUP BY")
    params.extend(active_params)
    if age_contexts:
        age_sql, age_params = age_filter_sql(age_contexts)
        query = query.replace("            GROUP BY", f"            AND {age_sql}\n            GROUP BY")
        params.extend(age_params)
    rows = connection.execute(query, tuple(params)).fetchall()
    return [dict(row) for row in rows]


def fetch_swimmer_detail_swimmer_row(
    connection: sqlite3.Connection,
    swimmer_id: int,
    *,
    season_id: int | None = None,
    course_type: str | None = None,
) -> dict[str, Any] | None:
    active_sql, active_params = active_swimmer_filter_sql(
        connection,
        "s.swimmer_id",
        season_id=season_id,
        course_type=course_type,
    )
    row = connection.execute(
        f"""
        SELECT
            s.swimmer_id,
            s.name,
            s.gender,
            s.swimmer_age,
            p.birth_date AS _birth_date,
            s.last_synced_at,
            s.last_error,
            COUNT(r.event_id) AS result_count,
            COUNT(DISTINCT r.event_id) AS event_count,
            COUNT(DISTINCT r.meet_id) AS meet_count
        FROM swimmers s
        LEFT JOIN swimmer_identity_profiles p ON p.swimmer_id = s.swimmer_id
        LEFT JOIN results r ON r.swimmer_id = s.swimmer_id
        WHERE s.swimmer_id = ?
          AND {active_sql}
        GROUP BY s.swimmer_id, s.name, s.gender, s.swimmer_age, p.birth_date, s.last_synced_at, s.last_error
        """,
        (swimmer_id, *active_params),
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
    scope_season_id = int(season_id) if str(season_id).isdigit() else None
    active_sql, active_params = active_swimmer_filter_sql(
        connection,
        "s.swimmer_id",
        season_id=scope_season_id,
        course_type=course_type or None,
    )
    clauses = [
        "r.swimmer_id = ?",
        "(? = '' OR r.event_name LIKE ?)",
    ]
    params: list[object] = [swimmer_id, event_search.strip(), f"%{event_search.strip()}%"]
    if season_id:
        clauses.append("CAST(r.season_id AS TEXT) = ?")
        params.append(season_id)
    if course_type in {"short", "long"}:
        clauses.append(f"({meet_course_type_for_date_sql('m.meet_date', 'r.event_course')}) = ?")
        params.append(course_type)
    if meet_ids:
        placeholders = ", ".join("?" for _ in meet_ids)
        clauses.append(f"r.meet_id IN ({placeholders})")
        params.extend(meet_ids)
    clauses.append(active_sql)
    params.extend(active_params)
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
            m.meet_name,
            m.meet_date,
            MIN(CASE WHEN r.time_seconds > 0 THEN r.time_seconds END) OVER (
                PARTITION BY r.event_name, COALESCE(r.event_course, '')
            ) AS personal_best_seconds
        FROM results r
        JOIN swimmers s ON s.swimmer_id = r.swimmer_id
        LEFT JOIN swimmer_identity_profiles p ON p.swimmer_id = r.swimmer_id
        LEFT JOIN swimmer_meets m ON m.swimmer_id = r.swimmer_id AND m.meet_id = r.meet_id
        WHERE {' AND '.join(clauses)}
        )
        SELECT *
        FROM filtered_results
        WHERE (? = 0 OR time_seconds = personal_best_seconds)
        ORDER BY
            CASE
                WHEN meet_date IS NULL THEN 1
                ELSE 0
            END,
            meet_date DESC,
            event_name ASC,
            time_seconds ASC
    """
    params.append(1 if pb_only else 0)
    rows = connection.execute(query, tuple(params)).fetchall()
    return [dict(row) for row in rows]


def fetch_swimmer_result_seasons(connection: sqlite3.Connection, swimmer_id: int) -> list[dict[str, Any]]:
    result_course_type_sql = meet_course_type_for_date_sql("m.meet_date", "r.event_course")
    rows = connection.execute(
        f"""
        SELECT season_id, course_type
        FROM (
            SELECT DISTINCT
                r.season_id,
                {result_course_type_sql} AS course_type
            FROM results r
            LEFT JOIN swimmer_meets m ON m.swimmer_id = r.swimmer_id AND m.meet_id = r.meet_id
            WHERE r.swimmer_id = ?
              AND r.season_id IS NOT NULL
              AND r.event_course IS NOT NULL
            UNION
            SELECT roster.season_id, roster.course_type
            FROM team_rosters roster
            JOIN team_roster_members member ON member.team_roster_id = roster.team_roster_id
            WHERE member.swimmer_id = ?
              AND roster.roster_kind = 'seasonal'
              AND roster.season_id IS NOT NULL
              AND roster.course_type IN ('short', 'long')
        )
        ORDER BY season_id DESC, CASE course_type WHEN 'short' THEN 0 ELSE 1 END
        """,
        (swimmer_id, swimmer_id),
    ).fetchall()
    season_ids = sorted({int(row["season_id"]) for row in rows}, reverse=True)
    return [
        {"season_id": season_id, "course_type": selected_course_type}
        for season_id in season_ids
        for selected_course_type in ("short", "long")
    ]


def fetch_swimmer_result_meets(
    connection: sqlite3.Connection,
    swimmer_id: int,
    *,
    season_id: str = "",
    course_type: str = "",
) -> list[dict[str, Any]]:
    scope_season_id = int(season_id) if str(season_id).isdigit() else None
    active_sql, active_params = active_swimmer_filter_sql(
        connection,
        "s.swimmer_id",
        season_id=scope_season_id,
        course_type=course_type or None,
    )
    clauses = ["r.swimmer_id = ?"]
    params: list[object] = [swimmer_id]
    if season_id:
        clauses.append("CAST(r.season_id AS TEXT) = ?")
        params.append(season_id)
    if course_type in {"short", "long"}:
        clauses.append(f"({meet_course_type_for_date_sql('m.meet_date', 'r.event_course')}) = ?")
        params.append(course_type)
    clauses.append(active_sql)
    params.extend(active_params)
    rows = connection.execute(
        f"""
        SELECT DISTINCT
            r.meet_id,
            COALESCE(m.meet_name, 'Unknown meet') AS name,
            m.meet_date AS start_date
        FROM results r
        JOIN swimmers s ON s.swimmer_id = r.swimmer_id
        LEFT JOIN swimmer_meets m ON m.swimmer_id = r.swimmer_id AND m.meet_id = r.meet_id
        WHERE {' AND '.join(clauses)}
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
            WHERE r.season_id IS NOT NULL AND {active_sql}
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


def list_roster_rows(
    connection: sqlite3.Connection,
    *,
    season_id: int,
    course_type: str,
    include_archived: bool = False,
) -> list[dict[str, Any]]:
    archive_sql = "" if include_archived else """
          AND NOT EXISTS (
              SELECT 1
              FROM team_roster_members archive_member
              JOIN team_rosters archive_roster
                ON archive_roster.team_roster_id = archive_member.team_roster_id
              WHERE archive_roster.roster_kind = 'archive'
                AND archive_member.swimmer_id = s.swimmer_id
          )
    """
    rows = connection.execute(
        f"""
        SELECT
            s.swimmer_id,
            s.name,
            s.gender,
            s.swimmer_age,
            s.usaswimming_id,
            s.swimmer_url,
            s.last_seen_at,
            p.first_name,
            p.last_name,
            p.preferred_name,
            p.birth_date,
            COALESCE(
                member.eligibility_age,
                MAX(
                    CASE
                        WHEN r.season_id = ?
                         AND CASE WHEN r.event_course = 'L' THEN 'long' ELSE 'short' END = ?
                        THEN r.swimmer_age
                    END
                )
            ) AS roster_swimmer_age,
            COUNT(DISTINCT r.event_id) AS result_count
        FROM team_rosters roster
        JOIN team_roster_members member ON member.team_roster_id = roster.team_roster_id
        JOIN swimmers s ON s.swimmer_id = member.swimmer_id
        LEFT JOIN swimmer_identity_profiles p ON p.swimmer_id = s.swimmer_id
        LEFT JOIN results r ON r.swimmer_id = s.swimmer_id
        WHERE roster.roster_kind = 'seasonal'
          AND roster.season_id = ?
          AND roster.course_type = ?
          AND s.last_error IS NULL
          {archive_sql}
        GROUP BY
            s.swimmer_id, s.name, s.gender, s.swimmer_age, s.usaswimming_id,
            s.swimmer_url, s.last_seen_at, p.first_name, p.last_name,
            p.preferred_name, p.birth_date, member.eligibility_age
        ORDER BY s.name COLLATE NOCASE
        """,
        (int(season_id), course_type, int(season_id), course_type),
    ).fetchall()
    return [dict(row) for row in rows]


def create_manual_swimmer_row(
    connection: sqlite3.Connection,
    *,
    display_name: str,
    gender: str,
    swimmer_age: int | None,
    usaswimming_id: str | None,
    first_name: str,
    last_name: str,
    preferred_name: str,
    birth_date: str | None,
    source_key: str,
    timestamp: str,
) -> int:
    source_url = f"manual://{source_key}"
    connection.execute(
        """
        INSERT INTO swimmers (
            name, gender, hometown, swimmer_age, roster_page, roster_url, swimmer_url,
            last_seen_at, last_synced_at, last_error, usaswimming_id
        ) VALUES (?, ?, NULL, ?, 0, ?, ?, ?, ?, NULL, ?)
        """,
        (
            display_name,
            gender,
            swimmer_age,
            source_url,
            source_url,
            timestamp,
            timestamp,
            usaswimming_id,
        ),
    )
    row = connection.execute(
        "SELECT swimmer_id FROM swimmers WHERE swimmer_url = ? ORDER BY swimmer_id DESC LIMIT 1",
        (source_url,),
    ).fetchone()
    if row is None:
        connection.rollback()
        raise RuntimeError("The swimmer was saved but could not be reopened.")
    swimmer_id = int(row["swimmer_id"])
    upsert_identity_profile(
        connection,
        swimmer_id,
        first_name=first_name,
        last_name=last_name,
        preferred_name=preferred_name,
        birth_date=birth_date,
        updated_at=timestamp,
    )
    connection.commit()
    return swimmer_id


def update_roster_swimmer_row(
    connection: sqlite3.Connection,
    swimmer_id: int,
    *,
    display_name: str,
    gender: str,
    swimmer_age: int | None,
    usaswimming_id: str | None,
    first_name: str,
    last_name: str,
    preferred_name: str,
    birth_date: str | None,
    timestamp: str,
) -> bool:
    exists = connection.execute(
        "SELECT 1 FROM swimmers WHERE swimmer_id = ? AND last_error IS NULL",
        (swimmer_id,),
    ).fetchone()
    if exists is None:
        return False
    connection.execute(
        """
        UPDATE swimmers
        SET name = ?, gender = ?, swimmer_age = ?, usaswimming_id = ?,
            last_seen_at = ?, last_synced_at = ?, last_error = NULL
        WHERE swimmer_id = ?
        """,
        (display_name, gender, swimmer_age, usaswimming_id, timestamp, timestamp, swimmer_id),
    )
    upsert_identity_profile(
        connection,
        swimmer_id,
        first_name=first_name,
        last_name=last_name,
        preferred_name=preferred_name,
        birth_date=birth_date,
        updated_at=timestamp,
    )
    connection.commit()
    return True
