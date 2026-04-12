from __future__ import annotations

import sqlite3
from typing import Any


def init_auth_db(connection: sqlite3.Connection) -> None:
    connection.executescript(
        """
        CREATE TABLE IF NOT EXISTS share_links (
            share_link_id INTEGER PRIMARY KEY AUTOINCREMENT,
            token_hash TEXT UNIQUE NOT NULL,
            label TEXT NOT NULL,
            created_by TEXT NOT NULL,
            created_at TEXT NOT NULL,
            expires_at TEXT NOT NULL,
            last_used_at TEXT,
            use_count INTEGER NOT NULL DEFAULT 0,
            max_uses INTEGER,
            share_scope TEXT NOT NULL DEFAULT 'results_page',
            allowed_season_id INTEGER,
            allowed_gender TEXT,
            allowed_age_group TEXT,
            revoked_at TEXT
        );

        CREATE INDEX IF NOT EXISTS idx_share_links_expires
        ON share_links (expires_at);
        """
    )
    columns = {row[1] for row in connection.execute("PRAGMA table_info(share_links)")}
    if "share_scope" not in columns:
        connection.execute("ALTER TABLE share_links ADD COLUMN share_scope TEXT NOT NULL DEFAULT 'results_page'")
    if "allowed_season_id" not in columns:
        connection.execute("ALTER TABLE share_links ADD COLUMN allowed_season_id INTEGER")
    if "allowed_gender" not in columns:
        connection.execute("ALTER TABLE share_links ADD COLUMN allowed_gender TEXT")
    if "allowed_age_group" not in columns:
        connection.execute("ALTER TABLE share_links ADD COLUMN allowed_age_group TEXT")
    connection.commit()


def fetch_share_link_by_id(connection: sqlite3.Connection, share_link_id: int) -> dict[str, Any] | None:
    row = connection.execute(
        """
        SELECT
            share_link_id,
            token_hash,
            label,
            created_by,
            created_at,
            expires_at,
            last_used_at,
            use_count,
            max_uses,
            share_scope,
            allowed_season_id,
            allowed_gender,
            allowed_age_group,
            revoked_at
        FROM share_links
        WHERE share_link_id = ?
        """,
        (share_link_id,),
    ).fetchone()
    return dict(row) if row else None


def fetch_share_link_by_token_hash(connection: sqlite3.Connection, token_hash: str) -> dict[str, Any] | None:
    row = connection.execute(
        """
        SELECT
            share_link_id,
            token_hash,
            label,
            created_by,
            created_at,
            expires_at,
            last_used_at,
            use_count,
            max_uses,
            share_scope,
            allowed_season_id,
            allowed_gender,
            allowed_age_group,
            revoked_at
        FROM share_links
        WHERE token_hash = ?
        """,
        (token_hash,),
    ).fetchone()
    return dict(row) if row else None


def increment_share_link_usage(connection: sqlite3.Connection, share_link_id: int, *, used_at: str) -> None:
    connection.execute("BEGIN IMMEDIATE")
    try:
        connection.execute(
            "UPDATE share_links SET use_count = use_count + 1, last_used_at = ? WHERE share_link_id = ?",
            (used_at, share_link_id),
        )
        connection.commit()
    except Exception:
        connection.rollback()
        raise


def create_share_link(
    connection: sqlite3.Connection,
    *,
    token_hash: str,
    label: str,
    created_by: str,
    created_at: str,
    expires_at: str,
    max_uses: int | None,
    share_scope: str,
    allowed_season_id: int | None,
    allowed_gender: str,
    allowed_age_group: str,
) -> int:
    connection.execute("BEGIN IMMEDIATE")
    try:
        cursor = connection.execute(
            """
            INSERT INTO share_links (
                token_hash,
                label,
                created_by,
                created_at,
                expires_at,
                max_uses,
                share_scope,
                allowed_season_id,
                allowed_gender,
                allowed_age_group
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                token_hash,
                label,
                created_by,
                created_at,
                expires_at,
                max_uses,
                share_scope,
                allowed_season_id,
                allowed_gender,
                allowed_age_group,
            ),
        )
        connection.commit()
        return int(cursor.lastrowid)
    except Exception:
        connection.rollback()
        raise


def list_share_links(connection: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = connection.execute(
        """
        SELECT
            share_link_id,
            label,
            created_by,
            created_at,
            expires_at,
            last_used_at,
            use_count,
            max_uses,
            share_scope,
            allowed_season_id,
            allowed_gender,
            allowed_age_group,
            revoked_at
        FROM share_links
        ORDER BY created_at DESC
        """
    ).fetchall()
    return [dict(row) for row in rows]


def revoke_share_link(connection: sqlite3.Connection, share_link_id: int, *, revoked_at: str) -> None:
    connection.execute("BEGIN IMMEDIATE")
    try:
        connection.execute(
            "UPDATE share_links SET revoked_at = ? WHERE share_link_id = ?",
            (revoked_at, share_link_id),
        )
        connection.commit()
    except Exception:
        connection.rollback()
        raise
