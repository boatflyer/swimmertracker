from __future__ import annotations

import sqlite3
from typing import Any


def fetch_dashboard_snapshot(
    connection: sqlite3.Connection,
    *,
    club_slug: str,
    today: str,
    now: str,
) -> dict[str, Any]:
    counts = connection.execute(
        """
        SELECT
            (SELECT COUNT(*) FROM swimmers) AS swimmer_count,
            (
                SELECT COUNT(*) FROM planned_meets
                WHERE start_date >= ? AND status != 'cancelled'
            ) AS upcoming_meet_count,
            (
                SELECT COUNT(*) FROM share_links
                WHERE revoked_at IS NULL AND expires_at > ?
            ) AS active_share_link_count,
            (
                SELECT COUNT(*) FROM coach_accounts
                WHERE club_slug = ?
                  AND is_active = 0
                  AND email_verified_at IS NOT NULL
            ) AS pending_coach_count
        """,
        (today, now, club_slug),
    ).fetchone()

    upcoming_meets = connection.execute(
        """
        SELECT
            m.planned_meet_id,
            m.name,
            m.start_date,
            m.end_date,
            m.venue,
            m.course,
            m.entry_deadline,
            m.status,
            COUNT(DISTINCT a.swimmer_id) AS swimmer_count,
            COUNT(DISTINCT CASE WHEN a.attendance_status = 'attending' THEN a.swimmer_id END) AS attending_count,
            COUNT(DISTINCT CASE WHEN a.attendance_status = 'undecided' THEN a.swimmer_id END) AS undecided_count,
            COUNT(DISTINCT l.imported_meet_id) AS imported_meet_count
        FROM planned_meets m
        LEFT JOIN planned_meet_attendance a ON a.planned_meet_id = m.planned_meet_id
        LEFT JOIN planned_meet_result_links l ON l.planned_meet_id = m.planned_meet_id
        WHERE m.start_date >= ? AND m.status != 'cancelled'
        GROUP BY m.planned_meet_id
        ORDER BY m.start_date ASC, m.name COLLATE NOCASE
        LIMIT 3
        """,
        (today,),
    ).fetchall()

    past_meets = connection.execute(
        """
        SELECT
            m.planned_meet_id,
            m.name,
            m.start_date,
            m.end_date,
            m.venue,
            m.course,
            m.status,
            COUNT(DISTINCT a.swimmer_id) AS swimmer_count,
            COUNT(DISTINCT CASE WHEN a.attendance_status = 'attending' THEN a.swimmer_id END) AS attending_count,
            COUNT(DISTINCT l.imported_meet_id) AS imported_meet_count
        FROM planned_meets m
        LEFT JOIN planned_meet_attendance a ON a.planned_meet_id = m.planned_meet_id
        LEFT JOIN planned_meet_result_links l ON l.planned_meet_id = m.planned_meet_id
        WHERE m.start_date < ? AND m.status != 'cancelled'
        GROUP BY m.planned_meet_id
        ORDER BY m.start_date DESC, m.name COLLATE NOCASE
        LIMIT 3
        """,
        (today,),
    ).fetchall()

    return {
        "counts": dict(counts) if counts else {},
        "upcoming_meets": [dict(row) for row in upcoming_meets],
        "past_meets": [dict(row) for row in past_meets],
    }
