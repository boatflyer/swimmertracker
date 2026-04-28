"""Repository helpers for swimmer groups (per-tenant via club_namespace)."""

from __future__ import annotations

import sqlite3
from typing import Any


def list_groups(connection: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = connection.execute(
        """
        SELECT
            g.group_id,
            g.name,
            g.description,
            g.created_at,
            g.created_by,
            g.updated_at,
            (
                SELECT COUNT(*) FROM swimmer_group_members m
                WHERE m.group_id = g.group_id
            ) AS member_count
        FROM swimmer_groups g
        ORDER BY g.name COLLATE NOCASE
        """
    ).fetchall()
    return [dict(row) for row in rows]


def fetch_group(connection: sqlite3.Connection, group_id: int) -> dict[str, Any] | None:
    row = connection.execute(
        """
        SELECT group_id, name, description, created_at, created_by, updated_at
        FROM swimmer_groups
        WHERE group_id = ?
        """,
        (group_id,),
    ).fetchone()
    return dict(row) if row else None


def fetch_group_member_ids(connection: sqlite3.Connection, group_id: int) -> set[int]:
    rows = connection.execute(
        "SELECT swimmer_id FROM swimmer_group_members WHERE group_id = ?",
        (group_id,),
    ).fetchall()
    return {int(row["swimmer_id"]) for row in rows}


def create_group(
    connection: sqlite3.Connection,
    *,
    name: str,
    description: str,
    created_by: str,
    created_at: str,
) -> int:
    cleaned_name = name.strip()
    if not cleaned_name:
        raise ValueError("Group name is required.")
    connection.execute("BEGIN IMMEDIATE")
    try:
        cursor = connection.execute(
            """
            INSERT INTO swimmer_groups (name, description, created_at, created_by, updated_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (cleaned_name, description.strip() or None, created_at, created_by, created_at),
        )
        connection.commit()
        # The temp-view INSTEAD-OF trigger swallows lastrowid, so look it up
        # explicitly by the unique name we just wrote.
        row = connection.execute(
            "SELECT group_id FROM swimmer_groups WHERE name = ?",
            (cleaned_name,),
        ).fetchone()
        if row is None:
            raise RuntimeError("Group insert succeeded but row was not found.")
        return int(row["group_id"])
    except sqlite3.IntegrityError as exc:
        connection.rollback()
        if "UNIQUE" in str(exc).upper():
            raise ValueError(f"A group named {cleaned_name!r} already exists.") from exc
        raise
    except Exception:
        connection.rollback()
        raise


def update_group(
    connection: sqlite3.Connection,
    group_id: int,
    *,
    name: str,
    description: str,
    updated_at: str,
) -> None:
    cleaned_name = name.strip()
    if not cleaned_name:
        raise ValueError("Group name is required.")
    connection.execute("BEGIN IMMEDIATE")
    try:
        connection.execute(
            """
            UPDATE swimmer_groups
            SET name = ?, description = ?, updated_at = ?
            WHERE group_id = ?
            """,
            (cleaned_name, description.strip() or None, updated_at, group_id),
        )
        connection.commit()
    except sqlite3.IntegrityError as exc:
        connection.rollback()
        if "UNIQUE" in str(exc).upper():
            raise ValueError(f"A group named {cleaned_name!r} already exists.") from exc
        raise
    except Exception:
        connection.rollback()
        raise


def delete_group(connection: sqlite3.Connection, group_id: int) -> None:
    connection.execute("BEGIN IMMEDIATE")
    try:
        connection.execute(
            "DELETE FROM swimmer_group_members WHERE group_id = ?",
            (group_id,),
        )
        connection.execute(
            "DELETE FROM swimmer_groups WHERE group_id = ?",
            (group_id,),
        )
        connection.commit()
    except Exception:
        connection.rollback()
        raise


def replace_group_members(
    connection: sqlite3.Connection,
    group_id: int,
    *,
    swimmer_ids: list[int],
    added_at: str,
) -> None:
    """Set the group's membership to exactly `swimmer_ids` (idempotent)."""
    cleaned = [int(sid) for sid in swimmer_ids if isinstance(sid, int) or str(sid).isdigit()]
    connection.execute("BEGIN IMMEDIATE")
    try:
        connection.execute(
            "DELETE FROM swimmer_group_members WHERE group_id = ?",
            (group_id,),
        )
        if cleaned:
            connection.executemany(
                """
                INSERT INTO swimmer_group_members (group_id, swimmer_id, added_at)
                VALUES (?, ?, ?)
                """,
                [(group_id, sid, added_at) for sid in cleaned],
            )
        connection.commit()
    except Exception:
        connection.rollback()
        raise
