from __future__ import annotations

import sqlite3
from datetime import date

from swimresults.shared.season import course_type_for_date, dashboard_season_id_for_date


def _roster_tables_available(connection: sqlite3.Connection) -> bool:
    names = {
        str(row[0])
        for row in connection.execute(
            """
            SELECT name FROM sqlite_temp_master
            WHERE name IN ('team_rosters', 'team_roster_members')
            UNION
            SELECT name FROM sqlite_master
            WHERE name IN ('team_rosters', 'team_roster_members')
            """
        ).fetchall()
    }
    return names == {"team_rosters", "team_roster_members"}


def active_swimmer_filter_sql(
    connection: sqlite3.Connection | None = None,
    swimmer_column: str = "s.swimmer_id",
    *,
    season_id: int | None = None,
    course_type: str | None = None,
) -> tuple[str, list[object]]:
    """Build the common active-roster visibility predicate."""
    if connection is not None:
        if not _roster_tables_available(connection):
            return "1 = 1", []
    else:
        return "1 = 1", []

    today = date.today()
    effective_season = (
        dashboard_season_id_for_date(today) if season_id is None else int(season_id)
    )
    effective_course_type = (
        course_type_for_date(today)
        if season_id is None and course_type is None
        else course_type
    )
    if effective_course_type:
        roster_rows = connection.execute(
            """
            SELECT team_roster_id
            FROM team_rosters
            WHERE roster_kind = 'seasonal'
              AND season_id = ?
              AND course_type = ?
            ORDER BY team_roster_id
            """,
            (effective_season, effective_course_type),
        ).fetchall()
    else:
        roster_rows = connection.execute(
            """
            SELECT team_roster_id
            FROM team_rosters
            WHERE roster_kind = 'seasonal'
              AND season_id = ?
            ORDER BY team_roster_id
            """,
            (effective_season,),
        ).fetchall()

    if not roster_rows:
        if effective_course_type:
            target_course_order = 0 if effective_course_type == "short" else 1
            previous = connection.execute(
                """
                SELECT team_roster_id
                FROM team_rosters
                WHERE roster_kind = 'seasonal'
                  AND season_id IS NOT NULL
                  AND course_type IN ('short', 'long')
                  AND (
                      season_id < ?
                      OR (
                          season_id = ?
                          AND CASE course_type WHEN 'short' THEN 0 ELSE 1 END < ?
                      )
                  )
                ORDER BY
                    season_id DESC,
                    CASE course_type WHEN 'short' THEN 0 ELSE 1 END DESC,
                    team_roster_id DESC
                LIMIT 1
                """,
                (effective_season, effective_season, target_course_order),
            ).fetchone()
        else:
            previous = connection.execute(
                """
                SELECT team_roster_id
                FROM team_rosters
                WHERE roster_kind = 'seasonal'
                  AND season_id IS NOT NULL
                  AND course_type IN ('short', 'long')
                  AND season_id < ?
                ORDER BY
                    season_id DESC,
                    CASE course_type WHEN 'short' THEN 0 ELSE 1 END DESC,
                    team_roster_id DESC
                LIMIT 1
                """,
                (effective_season,),
            ).fetchone()
        roster_rows = [previous] if previous is not None else []

    if not roster_rows:
        return "0 = 1", []

    roster_ids = [int(row[0]) for row in roster_rows]
    roster_placeholders = ", ".join("?" for _ in roster_ids)
    archive_sql = f"""
        NOT EXISTS (
            SELECT 1
            FROM team_roster_members archive_member
            JOIN team_rosters archive_roster
              ON archive_roster.team_roster_id = archive_member.team_roster_id
            WHERE archive_roster.roster_kind = 'archive'
              AND archive_member.swimmer_id = {swimmer_column}
        )
    """
    membership_sql = f"""
        AND EXISTS (
            SELECT 1
            FROM team_roster_members active_member
            WHERE active_member.team_roster_id IN ({roster_placeholders})
              AND active_member.swimmer_id = {swimmer_column}
        )
    """
    return f"{archive_sql} {membership_sql}", roster_ids


def selected_roster_filter_sql(
    connection, swimmer_column="s.swimmer_id", *, season_id=None, course_type=None
):
    if season_id is not None and course_type is not None:
        roster = connection.execute(
            "SELECT team_roster_id FROM team_rosters WHERE roster_kind = 'seasonal' AND season_id = ? AND course_type = ?",
            (season_id, course_type),
        ).fetchone()
        if roster is None:
            return "0 = 1", []
    return active_swimmer_filter_sql(
        connection, swimmer_column, season_id=season_id, course_type=course_type
    )
