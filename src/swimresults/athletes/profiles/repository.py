from __future__ import annotations

import sqlite3

from typing import Any, Mapping

from swimresults.imports.repository import upsert_identity_profile
from swimresults.shared.result_flags import eligible_result_sql
from swimresults.shared.result_origin import official_result_sql


def list_roster_rows(
    connection: sqlite3.Connection,
    *,
    season_id: int,
    course_type: str,
    include_archived: bool = False,
) -> list[dict[str, Any]]:
    archive_sql = (
        ""
        if include_archived
        else """
          AND NOT EXISTS (
              SELECT 1
              FROM team_roster_members archive_member
              JOIN team_rosters archive_roster
                ON archive_roster.team_roster_id = archive_member.team_roster_id
              WHERE archive_roster.roster_kind = 'archive'
                AND archive_member.swimmer_id = s.swimmer_id
          )
    """
    )
    rows = connection.execute(
        f"""
        SELECT
            s.swimmer_id,
            s.name,
            s.gender,
            s.swimmer_age,
            s.age_source, s.age_calculated_on, s.next_age_refresh_on,
            a.assignment_json AS _season_assignment,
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
        LEFT JOIN season_age_assignments a ON a.team_roster_id=roster.team_roster_id AND a.swimmer_id=s.swimmer_id
        LEFT JOIN swimmer_identity_profiles p ON p.swimmer_id = s.swimmer_id
        LEFT JOIN results r ON r.swimmer_id = s.swimmer_id
          AND {eligible_result_sql('r.flags')}
          AND {official_result_sql('r.origin')}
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
        SET name = ?, gender = ?, usaswimming_id = ?,
            last_seen_at = ?, last_synced_at = ?, last_error = NULL
        WHERE swimmer_id = ?
        """,
        (
            display_name,
            gender,
            usaswimming_id,
            timestamp,
            timestamp,
            swimmer_id,
        ),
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


def list_identity_rows(connection: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = connection.execute(
        """
        SELECT s.swimmer_id, s.name, s.gender, s.swimmer_age, s.usaswimming_id,
               p.first_name, p.last_name, p.preferred_name, p.birth_date,
               EXISTS (
                   SELECT 1
                   FROM team_roster_members archive_member
                   JOIN team_rosters archive_roster
                     ON archive_roster.team_roster_id = archive_member.team_roster_id
                   WHERE archive_roster.roster_kind = 'archive'
                     AND archive_member.swimmer_id = s.swimmer_id
               ) AS is_archived
        FROM swimmers s
        LEFT JOIN swimmer_identity_profiles p ON p.swimmer_id = s.swimmer_id
        WHERE s.last_error IS NULL
        ORDER BY s.swimmer_id
        """
    ).fetchall()
    return [dict(row) for row in rows]


def save_season_identity_profile(
    connection: sqlite3.Connection,
    values: Mapping[str, Any],
    *,
    swimmer_id: int | None,
    timestamp: str,
) -> int:
    if swimmer_id is None:
        source_url = f"roster-import://season/{values['usaswimming_id']}"
        connection.execute(
            """
            INSERT INTO swimmers (
                name, gender, hometown, swimmer_age, roster_page, roster_url,
                swimmer_url, last_seen_at, last_synced_at, last_error, usaswimming_id
            ) VALUES (?, ?, NULL, ?, 0, ?, ?, ?, ?, NULL, ?)
            """,
            (
                values["display_name"],
                values["gender"],
                None,
                source_url,
                source_url,
                timestamp,
                timestamp,
                values["usaswimming_id"],
            ),
        )
        row = connection.execute(
            "SELECT swimmer_id FROM swimmers WHERE usaswimming_id = ?",
            (values["usaswimming_id"],),
        ).fetchone()
        if row is None:
            raise RuntimeError(
                "The roster swimmer was saved but could not be reopened."
            )
        swimmer_id = int(row["swimmer_id"])
    else:
        connection.execute(
            """
            UPDATE swimmers
            SET name = ?, gender = ?, usaswimming_id = ?,
                last_seen_at = ?, last_synced_at = ?, last_error = NULL
            WHERE swimmer_id = ?
            """,
            (
                values["display_name"],
                values["gender"],
                values["usaswimming_id"],
                timestamp,
                timestamp,
                int(swimmer_id),
            ),
        )
    upsert_identity_profile(
        connection,
        int(swimmer_id),
        first_name=str(values["first_name"]),
        last_name=str(values["last_name"]),
        preferred_name=str(values.get("preferred_name") or ""),
        birth_date=str(values["birth_date"]),
        updated_at=timestamp,
    )
    return int(swimmer_id)
