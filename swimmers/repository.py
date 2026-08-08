from __future__ import annotations

import sqlite3
from typing import Any

from imports.repository import upsert_identity_profile
from shared.championship_calendar import AgeGroupContext, age_filter_sql


def fetch_swimmer_summary_rows(
    connection: sqlite3.Connection,
    *,
    search: str = "",
    gender: str = "",
    age_contexts: tuple[AgeGroupContext, ...] = (),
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
    if age_contexts:
        age_sql, age_params = age_filter_sql(age_contexts)
        query = query.replace("            GROUP BY", f"            AND {age_sql}\n            GROUP BY")
        params.extend(age_params)
    rows = connection.execute(query, tuple(params)).fetchall()
    return [dict(row) for row in rows]


def fetch_swimmer_detail_swimmer_row(connection: sqlite3.Connection, swimmer_id: int) -> dict[str, Any] | None:
    row = connection.execute(
        """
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
        GROUP BY s.swimmer_id, s.name, s.gender, s.swimmer_age, p.birth_date, s.last_synced_at, s.last_error
        """,
        (swimmer_id,),
    ).fetchone()
    return dict(row) if row else None


def fetch_swimmer_detail_results(
    connection: sqlite3.Connection,
    swimmer_id: int,
    *,
    event_search: str = "",
    course: str = "",
    season_id: str = "",
    pb_only: bool = False,
) -> list[dict[str, Any]]:
    query = """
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
            m.meet_date
        FROM results r
        JOIN swimmers s ON s.swimmer_id = r.swimmer_id
        LEFT JOIN swimmer_identity_profiles p ON p.swimmer_id = r.swimmer_id
        LEFT JOIN swimmer_meets m ON m.swimmer_id = r.swimmer_id AND m.meet_id = r.meet_id
        WHERE r.swimmer_id = ?
          AND (? = '' OR r.event_name LIKE ?)
          AND (? = '' OR COALESCE(r.event_course, '') = ?)
          AND (? = '' OR CAST(r.season_id AS TEXT) = ?)
          AND (? = 0 OR INSTR(',' || COALESCE(r.flags, '') || ',', ',PB,') > 0)
        ORDER BY
            CASE
                WHEN m.meet_date IS NULL THEN 1
                ELSE 0
            END,
            m.meet_date DESC,
            r.event_name ASC,
            r.time_seconds ASC
    """
    like_event = f"%{event_search.strip()}%"
    rows = connection.execute(
        query,
        (swimmer_id, event_search.strip(), like_event, course, course, season_id, season_id, 1 if pb_only else 0),
    ).fetchall()
    return [dict(row) for row in rows]


def fetch_swimmer_available_courses(connection: sqlite3.Connection, swimmer_id: int) -> list[str]:
    rows = connection.execute(
        "SELECT DISTINCT event_course FROM results WHERE swimmer_id = ? AND event_course IS NOT NULL ORDER BY event_course",
        (swimmer_id,),
    ).fetchall()
    return [row["event_course"] for row in rows]


def fetch_swimmer_available_seasons(connection: sqlite3.Connection, swimmer_id: int) -> list[int]:
    rows = connection.execute(
        "SELECT DISTINCT season_id FROM results WHERE swimmer_id = ? AND season_id IS NOT NULL ORDER BY season_id DESC",
        (swimmer_id,),
    ).fetchall()
    return [row["season_id"] for row in rows]


def fetch_available_season_ids(connection: sqlite3.Connection) -> list[int]:
    rows = connection.execute(
        "SELECT DISTINCT season_id FROM results WHERE season_id IS NOT NULL ORDER BY season_id DESC"
    ).fetchall()
    return [row["season_id"] for row in rows]


def list_roster_rows(connection: sqlite3.Connection) -> list[dict[str, Any]]:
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
            p.first_name,
            p.last_name,
            p.preferred_name,
            p.birth_date,
            COUNT(DISTINCT r.event_id) AS result_count
        FROM swimmers s
        LEFT JOIN swimmer_identity_profiles p ON p.swimmer_id = s.swimmer_id
        LEFT JOIN results r ON r.swimmer_id = s.swimmer_id
        WHERE s.last_error IS NULL
        GROUP BY
            s.swimmer_id, s.name, s.gender, s.swimmer_age, s.usaswimming_id,
            s.swimmer_url, s.last_seen_at, p.first_name, p.last_name,
            p.preferred_name, p.birth_date
        ORDER BY s.name COLLATE NOCASE
        """
    ).fetchall()
    return [dict(row) for row in rows]


def delete_roster_swimmer_row(connection: sqlite3.Connection, swimmer_id: int) -> bool:
    exists = connection.execute(
        "SELECT 1 FROM swimmers WHERE swimmer_id = ? AND last_error IS NULL",
        (swimmer_id,),
    ).fetchone()
    if exists is None:
        return False
    connection.execute("BEGIN IMMEDIATE")
    try:
        connection.execute("DELETE FROM planned_meet_entries WHERE swimmer_id = ?", (swimmer_id,))
        connection.execute("DELETE FROM swimmer_identity_aliases WHERE swimmer_id = ?", (swimmer_id,))
        connection.execute("DELETE FROM swimmer_identity_profiles WHERE swimmer_id = ?", (swimmer_id,))
        connection.execute("DELETE FROM results WHERE swimmer_id = ?", (swimmer_id,))
        connection.execute("DELETE FROM swimmer_meets WHERE swimmer_id = ?", (swimmer_id,))
        connection.execute("DELETE FROM swimmers WHERE swimmer_id = ?", (swimmer_id,))
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    return True


def clear_hy3_swimmer_links(connection: sqlite3.Connection, swimmer_id: int) -> None:
    connection.execute(
        "UPDATE hy3_members SET fmc_swimmer_id = NULL, fmc_name = NULL WHERE fmc_swimmer_id = ?",
        (swimmer_id,),
    )
    connection.execute(
        "UPDATE hy3_swimmer_records SET fmc_swimmer_id = NULL WHERE fmc_swimmer_id = ?",
        (swimmer_id,),
    )
    connection.commit()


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
