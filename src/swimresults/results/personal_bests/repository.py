from __future__ import annotations

import sqlite3
from typing import Any


def fetch_swimmer_for_manual_best(
    connection: sqlite3.Connection,
    swimmer_id: int,
    *,
    season_id: int,
    course_type: str,
) -> dict[str, Any] | None:
    row = connection.execute(
        """
        SELECT s.swimmer_id, s.name, s.gender, s.swimmer_age, p.birth_date
        FROM swimmers s
        LEFT JOIN swimmer_identity_profiles p ON p.swimmer_id = s.swimmer_id
        JOIN team_roster_members member ON member.swimmer_id = s.swimmer_id
        JOIN team_rosters roster ON roster.team_roster_id = member.team_roster_id
        WHERE s.swimmer_id = ?
          AND s.last_error IS NULL
          AND roster.roster_kind = 'seasonal'
          AND roster.season_id = ?
          AND roster.course_type = ?
          AND NOT EXISTS (
              SELECT 1
              FROM team_roster_members archive_member
              JOIN team_rosters archive_roster
                ON archive_roster.team_roster_id = archive_member.team_roster_id
              WHERE archive_member.swimmer_id = s.swimmer_id
                AND archive_roster.roster_kind = 'archive'
          )
        LIMIT 1
        """,
        (swimmer_id, season_id, course_type),
    ).fetchone()
    return dict(row) if row else None


def upsert_manual_personal_best(
    connection: sqlite3.Connection,
    *,
    swimmer_id: int,
    season_id: int,
    event_course: str,
    event_distance: int,
    event_stroke: str,
    time_text: str,
    time_seconds: float,
    timestamp: str,
    actor: str,
) -> None:
    existing = connection.execute(
        """
        SELECT created_at, created_by
        FROM manual_personal_bests
        WHERE swimmer_id = ? AND season_id = ? AND event_course = ?
          AND event_distance = ? AND event_stroke = ?
        """,
        (swimmer_id, season_id, event_course, event_distance, event_stroke),
    ).fetchone()
    connection.execute(
        """
        DELETE FROM manual_personal_bests
        WHERE swimmer_id = ? AND season_id = ? AND event_course = ?
          AND event_distance = ? AND event_stroke = ?
        """,
        (swimmer_id, season_id, event_course, event_distance, event_stroke),
    )
    connection.execute(
        """
        INSERT INTO manual_personal_bests (
            swimmer_id, season_id, event_course, event_distance, event_stroke,
            time_text, time_seconds, created_at, created_by, updated_at, updated_by
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            swimmer_id,
            season_id,
            event_course,
            event_distance,
            event_stroke,
            time_text,
            time_seconds,
            str(existing["created_at"] if existing else timestamp),
            str(existing["created_by"] if existing else actor),
            timestamp,
            actor,
        ),
    )


def fetch_manual_personal_best_rows(
    connection: sqlite3.Connection,
    swimmer_id: int,
    *,
    event_search: str = "",
    season_id: str = "",
    course_type: str = "",
) -> list[dict[str, Any]]:
    clauses = ["pb.swimmer_id = ?"]
    params: list[object] = [swimmer_id]
    if event_search.strip():
        clauses.append(
            "(CAST(pb.event_distance AS TEXT) || ' ' || "
            "CASE pb.event_stroke WHEN '1' THEN 'Free' WHEN '2' THEN 'Back' "
            "WHEN '3' THEN 'Breast' WHEN '4' THEN 'Fly' ELSE 'IM' END) LIKE ?"
        )
        params.append(f"%{event_search.strip()}%")
    if season_id:
        clauses.append("CAST(pb.season_id AS TEXT) = ?")
        params.append(season_id)
    if course_type == "short":
        clauses.append("pb.event_course IN ('Y', 'S')")
    elif course_type == "long":
        clauses.append("pb.event_course = 'L'")
    rows = connection.execute(
        f"""
        SELECT
            NULL AS meet_id,
            pb.season_id,
            NULL AS swimmer_age,
            s.swimmer_age AS current_swimmer_age,
            p.birth_date AS _birth_date,
            NULL AS event_age,
            'manual-pb:' || pb.season_id || ':' || pb.event_course || ':' ||
                pb.event_distance || ':' || pb.event_stroke AS event_id,
            CAST(pb.event_distance AS TEXT) || ' ' || pb.event_course || ' ' ||
                CASE pb.event_stroke
                    WHEN '1' THEN 'Free'
                    WHEN '2' THEN 'Back'
                    WHEN '3' THEN 'Breast'
                    WHEN '4' THEN 'Fly'
                    ELSE 'IM'
                END AS event_name,
            pb.event_course,
            pb.event_distance,
            pb.event_stroke,
            1 AS num_legs,
            NULL AS round_name,
            pb.time_text,
            pb.time_seconds,
            NULL AS place_text,
            NULL AS improvement_text,
            'Manual PB' AS flags,
            NULL AS result_url,
            NULL AS source_url,
            'Manual PB' AS meet_name,
            NULL AS meet_date,
            1 AS is_manual_pb
        FROM manual_personal_bests pb
        JOIN swimmers s ON s.swimmer_id = pb.swimmer_id
        LEFT JOIN swimmer_identity_profiles p ON p.swimmer_id = pb.swimmer_id
        WHERE {" AND ".join(clauses)}
          AND NOT EXISTS (
              SELECT 1
              FROM results r
              WHERE r.swimmer_id = pb.swimmer_id
                AND r.season_id >= pb.season_id
                AND r.event_course IN (
                    CASE pb.event_course WHEN 'S' THEN 'S' ELSE pb.event_course END,
                    CASE pb.event_course WHEN 'S' THEN 'M' ELSE pb.event_course END
                )
                AND r.event_distance = pb.event_distance
                AND r.event_stroke = pb.event_stroke
                AND r.time_seconds > 0
                AND r.time_seconds <= pb.time_seconds
          )
        ORDER BY pb.season_id DESC, pb.event_distance, pb.event_stroke
        """,
        tuple(params),
    ).fetchall()
    return [dict(row) for row in rows]
