from __future__ import annotations
from swimresults.shared.season_age_scope import assignment_sql

import sqlite3
from typing import Any
from swimresults.shared.result_flags import eligible_result_sql
from swimresults.shared.result_origin import manual_result_sql, official_result_sql


def fetch_swimmer_for_manual_best(
    connection: sqlite3.Connection,
    swimmer_id: int,
    *,
    season_id: int,
    course_type: str,
) -> dict[str, Any] | None:
    row = connection.execute(
        f"""
        SELECT s.swimmer_id, s.name, s.gender, s.swimmer_age, p.birth_date,
               {assignment_sql("s.swimmer_id", season_id, course_type)} AS _season_assignment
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


def upsert_manual_result(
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
        FROM results
        WHERE swimmer_id = ? AND season_id = ? AND event_course = ?
          AND event_distance = ? AND event_stroke = ?
          AND origin = 'manual'
        """,
        (swimmer_id, season_id, event_course, event_distance, event_stroke),
    ).fetchone()
    connection.execute(
        """
        DELETE FROM results
        WHERE swimmer_id = ? AND season_id = ? AND event_course = ?
          AND event_distance = ? AND event_stroke = ?
          AND origin = 'manual'
        """,
        (swimmer_id, season_id, event_course, event_distance, event_stroke),
    )
    event_name = (
        f"{event_distance} {event_course} "
        + {
            "1": "Free",
            "2": "Back",
            "3": "Breast",
            "4": "Fly",
            "5": "IM",
        }[event_stroke]
    )
    connection.execute(
        """
        INSERT INTO results (
            swimmer_id, meet_id, season_id, swimmer_age, event_age,
            event_id, event_name, event_course, event_distance, event_stroke,
            num_legs, round_name, time_text, time_seconds, place_text,
            improvement_text, flags, result_url, source_url, origin,
            created_at, created_by, updated_at, updated_by
        ) VALUES (
            ?, NULL, ?, NULL, NULL,
            ?, ?, ?, ?, ?,
            1, NULL, ?, ?, NULL,
            NULL, NULL, NULL, NULL, 'manual',
            ?, ?, ?, ?
        )
        """,
        (
            swimmer_id,
            season_id,
            f"manual-pb:{season_id}:{event_course}:{event_distance}:{event_stroke}",
            event_name,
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


def fetch_active_manual_result_rows(
    connection: sqlite3.Connection,
    swimmer_id: int,
    *,
    event_search: str = "",
    season_id: str = "",
    course_type: str = "",
) -> list[dict[str, Any]]:
    clauses = ["manual.swimmer_id = ?", manual_result_sql("manual.origin")]
    params: list[object] = [swimmer_id]
    if event_search.strip():
        clauses.append("manual.event_name LIKE ?")
        params.append(f"%{event_search.strip()}%")
    if season_id:
        clauses.append("CAST(manual.season_id AS TEXT) = ?")
        params.append(season_id)
    if course_type == "short":
        clauses.append("manual.event_course IN ('Y', 'S')")
    elif course_type == "long":
        clauses.append("manual.event_course = 'L'")
    rows = connection.execute(
        f"""
        WITH ranked_manual AS (
            SELECT manual.*,
                ROW_NUMBER() OVER (
                    PARTITION BY manual.swimmer_id, manual.event_course,
                                 manual.event_distance, manual.event_stroke
                    ORDER BY manual.season_id DESC, manual.updated_at DESC
                ) AS manual_rank
            FROM results manual
            WHERE {" AND ".join(clauses)}
        )
        SELECT
            manual.meet_id,
            manual.season_id,
            manual.swimmer_age,
            s.swimmer_age AS current_swimmer_age,
            p.birth_date AS _birth_date,
            manual.event_age,
            manual.event_id,
            manual.event_name,
            manual.event_course,
            manual.event_distance,
            manual.event_stroke,
            manual.num_legs,
            manual.round_name,
            manual.time_text,
            manual.time_seconds,
            manual.place_text,
            manual.improvement_text,
            manual.flags,
            manual.result_url,
            manual.source_url,
            manual.origin,
            NULL AS meet_name,
            NULL AS meet_date,
            1 AS is_manual_pb
        FROM ranked_manual manual
        JOIN swimmers s ON s.swimmer_id = manual.swimmer_id
        LEFT JOIN swimmer_identity_profiles p ON p.swimmer_id = manual.swimmer_id
        WHERE manual.manual_rank = 1
          AND NOT EXISTS (
              SELECT 1 FROM results official
              WHERE official.swimmer_id = manual.swimmer_id
                AND {official_result_sql('official.origin')}
                AND official.season_id >= manual.season_id
                AND official.event_course IN (
                    CASE manual.event_course WHEN 'S' THEN 'S' ELSE manual.event_course END,
                    CASE manual.event_course WHEN 'S' THEN 'M' ELSE manual.event_course END
                )
                AND official.event_distance = manual.event_distance
                AND official.event_stroke = manual.event_stroke
                AND official.time_seconds > 0
                AND official.time_seconds <= manual.time_seconds
                AND {eligible_result_sql('official.flags')}
          )
        ORDER BY manual.season_id DESC, manual.event_distance, manual.event_stroke
        """,
        tuple(params),
    ).fetchall()
    return [dict(row) for row in rows]
