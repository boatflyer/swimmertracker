from __future__ import annotations

import sqlite3
from datetime import date

from .season import course_type_for_date, dashboard_season_id_for_date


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
    """Build the common current-roster visibility predicate.

    Before the first seasonal roster is configured, every non-archived legacy
    swimmer remains visible. Once a roster exists for the selected season, only
    its members remain visible.
    """
    if connection is not None:
        if not _roster_tables_available(connection):
            return "1 = 1", []

    today = date.today()
    effective_season = dashboard_season_id_for_date(today) if season_id is None else int(season_id)
    effective_course_type = course_type_for_date(today) if season_id is None and course_type is None else course_type
    course_sql = " AND current_roster.course_type = ?" if effective_course_type else ""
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
    current_sql = f"""
        AND (
            NOT EXISTS (
                SELECT 1
                FROM team_rosters current_roster
                WHERE current_roster.roster_kind = 'seasonal'
                  AND current_roster.season_id = ?
                  {course_sql}
            )
            OR EXISTS (
                SELECT 1
                FROM team_roster_members current_member
                JOIN team_rosters current_roster
                  ON current_roster.team_roster_id = current_member.team_roster_id
                WHERE current_roster.roster_kind = 'seasonal'
                  AND current_roster.season_id = ?
                  {course_sql}
                  AND current_member.swimmer_id = {swimmer_column}
            )
        )
    """
    params: list[object] = [effective_season]
    if effective_course_type:
        params.append(effective_course_type)
    params.append(effective_season)
    if effective_course_type:
        params.append(effective_course_type)
    return f"{archive_sql} {current_sql}", params
