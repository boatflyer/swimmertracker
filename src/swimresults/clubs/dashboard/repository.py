from __future__ import annotations

import sqlite3
from typing import Any

from swimresults.athletes.rosters.repository import (
    fetch_season_roster,
    list_current_season_members,
)
from swimresults.shared.roster_scope import active_swimmer_filter_sql


def fetch_dashboard_snapshot(
    connection: sqlite3.Connection,
    *,
    club_slug: str,
    today: str,
    now: str,
    dashboard_season_id: int,
    dashboard_course_type: str,
    meet_season_id: int,
) -> dict[str, Any]:
    current_roster = fetch_season_roster(
        connection, dashboard_season_id, dashboard_course_type
    )
    active_members = list_current_season_members(
        connection,
        season_id=dashboard_season_id,
        course_type=dashboard_course_type,
    )
    active_sql, active_params = active_swimmer_filter_sql(
        connection,
        "s.swimmer_id",
        season_id=dashboard_season_id,
        course_type=dashboard_course_type,
    )
    counts = connection.execute(
        """
        SELECT
            (
                SELECT COUNT(*)
                FROM planned_meets
                WHERE start_date <= ?
                  AND COALESCE(end_date, start_date) >= ?
                  AND status NOT IN ('cancelled', 'completed')
                  AND season_id = ?
            ) AS in_progress_meet_count,
            (
                SELECT COUNT(*) FROM share_links
                WHERE revoked_at IS NULL AND expires_at > ?
            ) AS active_share_link_count,
            (
                SELECT COUNT(*) FROM coach_accounts
                WHERE club_slug = ?
                  AND is_active = 0
                  AND email_verified_at IS NOT NULL
            ) AS pending_coach_count,
            (
                SELECT COUNT(*)
                FROM planned_meets
                WHERE start_date > ?
                  AND status != 'cancelled'
                  AND season_id = ?
            ) AS upcoming_meet_count
        """,
        (today, today, meet_season_id, now, club_slug, today, dashboard_season_id),
    ).fetchone()

    upcoming_meets = connection.execute(
        f"""
        SELECT
            m.planned_meet_id,
            m.name,
            m.start_date,
            m.end_date,
            m.venue,
            m.course,
            m.entry_deadline,
            m.status,
            (
                SELECT COUNT(DISTINCT e.swimmer_id)
                FROM planned_meet_entries e
                JOIN swimmers s ON s.swimmer_id = e.swimmer_id
                WHERE e.planned_meet_id = m.planned_meet_id
                  AND {active_sql}
            ) AS entered_swimmer_count,
            (
                SELECT COUNT(*)
                FROM planned_meet_entries e
                JOIN swimmers s ON s.swimmer_id = e.swimmer_id
                WHERE e.planned_meet_id = m.planned_meet_id
                  AND {active_sql}
            ) AS entry_count,
            (SELECT COUNT(DISTINCT l.imported_meet_id) FROM planned_meet_result_links l WHERE l.planned_meet_id = m.planned_meet_id) AS imported_meet_count
        FROM planned_meets m
        WHERE m.start_date > ? AND m.status != 'cancelled' AND m.season_id = ?
        ORDER BY m.start_date ASC, m.name COLLATE NOCASE
        """,
        (*active_params, *active_params, today, dashboard_season_id),
    ).fetchall()

    past_meets = connection.execute(
        f"""
        SELECT
            m.planned_meet_id,
            m.name,
            m.start_date,
            m.end_date,
            m.venue,
            m.course,
            m.status,
            (
                SELECT COUNT(DISTINCT e.swimmer_id)
                FROM planned_meet_entries e
                JOIN swimmers s ON s.swimmer_id = e.swimmer_id
                WHERE e.planned_meet_id = m.planned_meet_id
                  AND {active_sql}
            ) AS entered_swimmer_count,
            (
                SELECT COUNT(*)
                FROM planned_meet_entries e
                JOIN swimmers s ON s.swimmer_id = e.swimmer_id
                WHERE e.planned_meet_id = m.planned_meet_id
                  AND {active_sql}
            ) AS entry_count,
            (SELECT COUNT(DISTINCT l.imported_meet_id) FROM planned_meet_result_links l WHERE l.planned_meet_id = m.planned_meet_id) AS imported_meet_count
        FROM planned_meets m
        WHERE COALESCE(m.end_date, m.start_date) < ? AND m.status != 'cancelled' AND m.season_id = ?
        ORDER BY m.start_date DESC, m.name COLLATE NOCASE
        """,
        (*active_params, *active_params, today, meet_season_id),
    ).fetchall()

    return {
        "counts": dict(counts) if counts else {},
        "active_swimmer_count": len(active_members),
        "current_roster": current_roster,
        "missing_identity": [
            row
            for row in active_members
            if not row.get("first_name")
            or not row.get("last_name")
            or not row.get("birth_date")
            or row.get("gender") not in {"F", "M"}
            or not row.get("usaswimming_id")
        ],
        "upcoming_meets": [dict(row) for row in upcoming_meets],
        "past_meets": [dict(row) for row in past_meets],
    }
