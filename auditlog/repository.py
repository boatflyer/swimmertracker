from __future__ import annotations

import sqlite3
from typing import Any


def insert_audit_log(connection: sqlite3.Connection, entry: dict[str, Any]) -> int:
    cursor = connection.execute(
        """
        INSERT INTO audit_logs (
            occurred_at, level, category, action, description, club_slug,
            actor_type, actor_id, actor_email, ip_address, user_agent,
            request_id, method, path, status_code, metadata_json,
            exception_type, traceback_text
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            entry["occurred_at"],
            entry["level"],
            entry["category"],
            entry["action"],
            entry["description"],
            entry.get("club_slug"),
            entry["actor_type"],
            entry.get("actor_id"),
            entry.get("actor_email"),
            entry.get("ip_address"),
            entry.get("user_agent"),
            entry.get("request_id"),
            entry.get("method"),
            entry.get("path"),
            entry.get("status_code"),
            entry["metadata_json"],
            entry.get("exception_type"),
            entry.get("traceback_text"),
        ),
    )
    return int(cursor.lastrowid)


def prune_audit_logs(connection: sqlite3.Connection, *, before: str) -> int:
    cursor = connection.execute(
        "DELETE FROM audit_logs WHERE occurred_at < ?",
        (before,),
    )
    return int(cursor.rowcount)


def list_audit_logs(
    connection: sqlite3.Connection,
    *,
    level: str = "",
    club_slug: str = "",
    action: str = "",
    limit: int = 200,
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if level:
        clauses.append("level = ?")
        params.append(level)
    if club_slug:
        clauses.append("club_slug = ?")
        params.append(club_slug)
    if action:
        clauses.append("action = ?")
        params.append(action)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    params.append(max(1, min(int(limit), 500)))
    rows = connection.execute(
        f"""
        SELECT
            audit_log_id, occurred_at, level, category, action, description,
            club_slug, actor_type, actor_id, actor_email, ip_address,
            user_agent, request_id, method, path, status_code, metadata_json,
            exception_type, traceback_text
        FROM audit_logs
        {where}
        ORDER BY audit_log_id DESC
        LIMIT ?
        """,
        tuple(params),
    ).fetchall()
    return [dict(row) for row in rows]


def audit_summary(connection: sqlite3.Connection, *, since: str) -> dict[str, int]:
    row = connection.execute(
        """
        SELECT
            COUNT(*) AS total,
            SUM(CASE WHEN occurred_at >= ? THEN 1 ELSE 0 END) AS recent,
            SUM(CASE WHEN occurred_at >= ? AND level = 'error' THEN 1 ELSE 0 END) AS recent_errors
        FROM audit_logs
        """,
        (since, since),
    ).fetchone()
    return {
        "total": int(row["total"] or 0),
        "recent": int(row["recent"] or 0),
        "recent_errors": int(row["recent_errors"] or 0),
    }


def distinct_actions(connection: sqlite3.Connection) -> list[str]:
    rows = connection.execute(
        "SELECT DISTINCT action FROM audit_logs ORDER BY action"
    ).fetchall()
    return [str(row[0]) for row in rows]


def distinct_club_slugs(connection: sqlite3.Connection) -> list[str]:
    rows = connection.execute(
        """
        SELECT DISTINCT club_slug
        FROM audit_logs
        WHERE club_slug IS NOT NULL AND club_slug <> ''
        ORDER BY club_slug COLLATE NOCASE
        """
    ).fetchall()
    return [str(row[0]) for row in rows]
