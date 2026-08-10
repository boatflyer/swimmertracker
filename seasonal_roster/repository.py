from __future__ import annotations

import sqlite3
from datetime import date
from typing import Any

from shared.season import course_type_for_date, dashboard_season_id_for_date, roster_season_label


def fetch_archive_roster(connection: sqlite3.Connection) -> dict[str, Any] | None:
    row = connection.execute(
        """
        SELECT team_roster_id, name, roster_kind, season_id, course_type,
               owner_only, created_at, created_by, updated_at, updated_by
        FROM team_rosters
        WHERE roster_kind = 'archive'
        LIMIT 1
        """
    ).fetchone()
    return dict(row) if row else None


def fetch_season_roster(
    connection: sqlite3.Connection,
    season_id: int,
    course_type: str,
) -> dict[str, Any] | None:
    row = connection.execute(
        """
        SELECT team_roster_id, name, roster_kind, season_id, course_type,
               owner_only, created_at, created_by, updated_at, updated_by
        FROM team_rosters
        WHERE roster_kind = 'seasonal' AND season_id = ? AND course_type = ?
        LIMIT 1
        """,
        (int(season_id), str(course_type)),
    ).fetchone()
    return dict(row) if row else None


def list_known_season_rosters(connection: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = connection.execute(
        """
        SELECT team_roster_id, season_id, course_type, name
        FROM team_rosters
        WHERE roster_kind = 'seasonal'
          AND season_id IS NOT NULL
          AND course_type IN ('short', 'long')
        ORDER BY season_id DESC, CASE course_type WHEN 'long' THEN 0 ELSE 1 END
        """
    ).fetchall()
    return [dict(row) for row in rows]


def list_season_members(
    connection: sqlite3.Connection,
    season_id: int,
    course_type: str,
    *,
    include_archived: bool = False,
) -> list[dict[str, Any]]:
    archive_clause = "" if include_archived else """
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
            s.last_error,
            p.first_name,
            p.last_name,
            p.preferred_name,
            p.birth_date,
            m.added_at AS roster_added_at,
            m.added_by AS roster_added_by,
            m.updated_at AS roster_updated_at,
            m.updated_by AS roster_updated_by
        FROM team_rosters roster
        JOIN team_roster_members m ON m.team_roster_id = roster.team_roster_id
        JOIN swimmers s ON s.swimmer_id = m.swimmer_id
        LEFT JOIN swimmer_identity_profiles p ON p.swimmer_id = s.swimmer_id
        WHERE roster.roster_kind = 'seasonal'
          AND roster.season_id = ?
          AND roster.course_type = ?
          AND s.last_error IS NULL
          {archive_clause}
        ORDER BY s.name COLLATE NOCASE
        """,
        (int(season_id), str(course_type)),
    ).fetchall()
    return [dict(row) for row in rows]


def list_fallback_last_season_members(connection: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = connection.execute(
        """
        SELECT
            s.swimmer_id,
            s.name,
            s.gender,
            s.swimmer_age,
            s.usaswimming_id,
            s.swimmer_url,
            s.last_seen_at,
            s.last_error,
            p.first_name,
            p.last_name,
            p.preferred_name,
            p.birth_date
        FROM swimmers s
        LEFT JOIN swimmer_identity_profiles p ON p.swimmer_id = s.swimmer_id
        WHERE s.last_error IS NULL
          AND NOT EXISTS (
              SELECT 1
              FROM team_roster_members archive_member
              JOIN team_rosters archive_roster
                ON archive_roster.team_roster_id = archive_member.team_roster_id
              WHERE archive_roster.roster_kind = 'archive'
                AND archive_member.swimmer_id = s.swimmer_id
          )
        ORDER BY s.name COLLATE NOCASE
        """
    ).fetchall()
    return [dict(row) for row in rows]


def list_current_season_members(
    connection: sqlite3.Connection,
    *,
    season_id: int | None = None,
    course_type: str | None = None,
) -> list[dict[str, Any]]:
    today = date.today()
    effective_season = dashboard_season_id_for_date(today) if season_id is None else int(season_id)
    effective_course_type = course_type_for_date(today) if course_type is None else str(course_type)
    if fetch_season_roster(connection, effective_season, effective_course_type) is None:
        return list_fallback_last_season_members(connection)
    return list_season_members(connection, effective_season, effective_course_type)


def list_archive_members(connection: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = connection.execute(
        """
        SELECT
            s.swimmer_id,
            s.name,
            s.gender,
            s.swimmer_age,
            s.usaswimming_id,
            s.swimmer_url,
            p.first_name,
            p.last_name,
            p.preferred_name,
            p.birth_date,
            archive_member.added_at AS archived_at,
            archive_member.added_by AS archived_by,
            COUNT(DISTINCT r.meet_id) AS meet_count,
            COUNT(r.event_id) AS result_count
        FROM team_rosters archive_roster
        JOIN team_roster_members archive_member
          ON archive_member.team_roster_id = archive_roster.team_roster_id
        JOIN swimmers s ON s.swimmer_id = archive_member.swimmer_id
        LEFT JOIN swimmer_identity_profiles p ON p.swimmer_id = s.swimmer_id
        LEFT JOIN results r ON r.swimmer_id = s.swimmer_id
        WHERE archive_roster.roster_kind = 'archive'
        GROUP BY
            s.swimmer_id, s.name, s.gender, s.swimmer_age, s.usaswimming_id,
            s.swimmer_url, p.first_name, p.last_name, p.preferred_name,
            p.birth_date, archive_member.added_at, archive_member.added_by
        ORDER BY s.name COLLATE NOCASE
        """
    ).fetchall()
    return [dict(row) for row in rows]


def fetch_archive_history(connection: sqlite3.Connection, swimmer_id: int) -> dict[str, Any] | None:
    swimmer = connection.execute(
        """
        SELECT
            s.swimmer_id,
            s.name,
            s.gender,
            s.swimmer_age,
            s.usaswimming_id,
            p.first_name,
            p.last_name,
            p.preferred_name,
            p.birth_date,
            archive_member.added_at AS archived_at,
            archive_member.added_by AS archived_by
        FROM team_rosters archive_roster
        JOIN team_roster_members archive_member
          ON archive_member.team_roster_id = archive_roster.team_roster_id
        JOIN swimmers s ON s.swimmer_id = archive_member.swimmer_id
        LEFT JOIN swimmer_identity_profiles p ON p.swimmer_id = s.swimmer_id
        WHERE archive_roster.roster_kind = 'archive'
          AND s.swimmer_id = ?
        LIMIT 1
        """,
        (int(swimmer_id),),
    ).fetchone()
    if swimmer is None:
        return None
    meets = connection.execute(
        """
        SELECT meet_id, meet_name, meet_date, meet_url, source_url
        FROM swimmer_meets
        WHERE swimmer_id = ?
        ORDER BY COALESCE(meet_date, '') DESC, meet_id DESC
        """,
        (int(swimmer_id),),
    ).fetchall()
    results = connection.execute(
        """
        SELECT
            r.meet_id,
            r.season_id,
            r.event_name,
            r.event_course,
            r.event_distance,
            r.event_stroke,
            r.round_name,
            r.time_text,
            r.time_seconds,
            r.place_text,
            m.meet_name,
            m.meet_date
        FROM results r
        LEFT JOIN swimmer_meets m
          ON m.swimmer_id = r.swimmer_id AND m.meet_id = r.meet_id
        WHERE r.swimmer_id = ?
        ORDER BY COALESCE(m.meet_date, '') DESC, r.meet_id DESC, r.event_name, r.time_seconds
        LIMIT 500
        """,
        (int(swimmer_id),),
    ).fetchall()
    payload = dict(swimmer)
    payload["meets"] = [dict(row) for row in meets]
    payload["results"] = [dict(row) for row in results]
    payload["meet_count"] = len(meets)
    payload["result_count"] = len(results)
    return payload


def fetch_swimmer_archive_status(connection: sqlite3.Connection, swimmer_id: int) -> bool:
    return connection.execute(
        """
        SELECT 1
        FROM team_roster_members member
        JOIN team_rosters roster ON roster.team_roster_id = member.team_roster_id
        WHERE roster.roster_kind = 'archive' AND member.swimmer_id = ?
        LIMIT 1
        """,
        (int(swimmer_id),),
    ).fetchone() is not None


def list_archivable_swimmer_ids(
    connection: sqlite3.Connection,
    swimmer_ids: set[int],
) -> set[int]:
    if not swimmer_ids:
        return set()
    placeholders = ", ".join("?" for _ in swimmer_ids)
    rows = connection.execute(
        f"""
        SELECT s.swimmer_id
        FROM swimmers s
        WHERE s.swimmer_id IN ({placeholders})
          AND s.last_error IS NULL
          AND NOT EXISTS (
              SELECT 1
              FROM team_roster_members member
              JOIN team_rosters roster
                ON roster.team_roster_id = member.team_roster_id
              WHERE roster.roster_kind = 'archive'
                AND member.swimmer_id = s.swimmer_id
          )
        """,
        tuple(sorted(swimmer_ids)),
    ).fetchall()
    return {int(row[0]) for row in rows}


def ensure_archive_roster(
    connection: sqlite3.Connection,
    *,
    timestamp: str,
    actor: str,
) -> int:
    row = fetch_archive_roster(connection)
    if row is not None:
        return int(row["team_roster_id"])
    connection.execute(
        """
        INSERT INTO team_rosters (
            name, roster_kind, season_id, course_type, owner_only,
            created_at, created_by, updated_at, updated_by
        ) VALUES ('Archive', 'archive', NULL, NULL, 1, ?, ?, ?, ?)
        """,
        (timestamp, actor, timestamp, actor),
    )
    row = fetch_archive_roster(connection)
    if row is None:
        raise RuntimeError("The Archive roster could not be created.")
    return int(row["team_roster_id"])


def create_or_update_season_roster(
    connection: sqlite3.Connection,
    *,
    season_id: int,
    course_type: str,
    timestamp: str,
    actor: str,
) -> int:
    existing = fetch_season_roster(connection, season_id, course_type)
    if existing is None:
        connection.execute(
            """
            INSERT INTO team_rosters (
                name, roster_kind, season_id, course_type, owner_only,
                created_at, created_by, updated_at, updated_by
            ) VALUES (?, 'seasonal', ?, ?, 0, ?, ?, ?, ?)
            """,
            (roster_season_label(season_id, course_type), int(season_id), course_type, timestamp, actor, timestamp, actor),
        )
        existing = fetch_season_roster(connection, season_id, course_type)
        if existing is None:
            raise RuntimeError("The seasonal roster could not be created.")
        return int(existing["team_roster_id"])
    connection.execute(
        """
        UPDATE team_rosters
        SET name = ?, updated_at = ?, updated_by = ?
        WHERE team_roster_id = ?
        """,
        (roster_season_label(season_id, course_type), timestamp, actor, int(existing["team_roster_id"])),
    )
    return int(existing["team_roster_id"])


def upsert_roster_member(
    connection: sqlite3.Connection,
    *,
    team_roster_id: int,
    swimmer_id: int,
    timestamp: str,
    actor: str,
) -> None:
    existing = connection.execute(
        """
        SELECT 1
        FROM team_roster_members
        WHERE team_roster_id = ? AND swimmer_id = ?
        LIMIT 1
        """,
        (int(team_roster_id), int(swimmer_id)),
    ).fetchone()
    if existing is None:
        connection.execute(
            """
            INSERT INTO team_roster_members (
                team_roster_id, swimmer_id, added_at, added_by, updated_at, updated_by
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (int(team_roster_id), int(swimmer_id), timestamp, actor, timestamp, actor),
        )
    else:
        connection.execute(
            """
            UPDATE team_roster_members
            SET updated_at = ?, updated_by = ?
            WHERE team_roster_id = ? AND swimmer_id = ?
            """,
            (timestamp, actor, int(team_roster_id), int(swimmer_id)),
        )


def remove_roster_member(connection: sqlite3.Connection, *, team_roster_id: int, swimmer_id: int) -> None:
    connection.execute(
        "DELETE FROM team_roster_members WHERE team_roster_id = ? AND swimmer_id = ?",
        (int(team_roster_id), int(swimmer_id)),
    )


def list_roster_member_ids(connection: sqlite3.Connection, team_roster_id: int) -> set[int]:
    rows = connection.execute(
        "SELECT swimmer_id FROM team_roster_members WHERE team_roster_id = ?",
        (int(team_roster_id),),
    ).fetchall()
    return {int(row[0]) for row in rows}
