from __future__ import annotations

import sqlite3
from typing import Any

from swimresults.platform.club_namespace import provision_club_namespace


def seed_clubs(
    connection: sqlite3.Connection,
    clubs: list[dict[str, Any]],
    *,
    created_at: str,
) -> None:
    connection.execute("BEGIN IMMEDIATE")
    try:
        has_default = bool(
            connection.execute(
                "SELECT 1 FROM clubs WHERE is_default = 1 LIMIT 1"
            ).fetchone()
        )
        new_namespaces = []
        for club in clubs:
            if (
                connection.execute(
                    "SELECT 1 FROM clubs WHERE slug = ?", (club["slug"],)
                ).fetchone()
                is None
            ):
                new_namespaces.append(club["namespace_slug"])
            make_default = bool(club.get("is_default")) and not has_default
            connection.execute(
                """
                INSERT OR IGNORE INTO clubs (
                    slug, namespace_slug, display_name, team_codes,
                    coach_email_domains, is_default, created_at, updated_at, created_by
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'bootstrap')
                """,
                (
                    club["slug"],
                    club["namespace_slug"],
                    club["display_name"],
                    club["team_codes"],
                    club["coach_email_domains"],
                    1 if make_default else 0,
                    created_at,
                    created_at,
                ),
            )
            has_default = has_default or make_default
        default_count = connection.execute(
            "SELECT COUNT(*) FROM clubs WHERE is_default = 1"
        ).fetchone()[0]
        if not default_count:
            first = connection.execute(
                "SELECT club_id FROM clubs ORDER BY club_id LIMIT 1"
            ).fetchone()
            if first is not None:
                connection.execute(
                    "UPDATE clubs SET is_default = 1 WHERE club_id = ?",
                    (int(first[0]),),
                )
        connection.commit()
        for namespace in new_namespaces:
            provision_club_namespace(
                connection,
                namespace,
                include_results_tables=True,
                include_hy3_tables=True,
            )
    except Exception:
        connection.rollback()
        raise


def list_clubs(connection: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = connection.execute(
        """
        SELECT
            club_id, slug, namespace_slug, display_name, team_codes,
            coach_email_domains, is_default, created_at, updated_at, created_by
        FROM clubs
        WHERE retired_at IS NULL
        ORDER BY is_default DESC, display_name COLLATE NOCASE, slug
        """
    ).fetchall()
    return [dict(row) for row in rows]


def fetch_club(connection: sqlite3.Connection, club_id: int) -> dict[str, Any] | None:
    row = connection.execute(
        """
        SELECT
            club_id, slug, namespace_slug, display_name, team_codes,
            coach_email_domains, is_default, created_at, updated_at, created_by
        FROM clubs
        WHERE club_id = ? AND retired_at IS NULL
        """,
        (club_id,),
    ).fetchone()
    return dict(row) if row else None


def fetch_club_by_slug(
    connection: sqlite3.Connection, slug: str
) -> dict[str, Any] | None:
    row = connection.execute(
        """
        SELECT
            club_id, slug, namespace_slug, display_name, team_codes,
            coach_email_domains, is_default, created_at, updated_at, created_by
        FROM clubs
        WHERE slug = ? AND retired_at IS NULL
        """,
        (slug,),
    ).fetchone()
    return dict(row) if row else None


def create_club(
    connection: sqlite3.Connection,
    *,
    slug: str,
    namespace_slug: str,
    display_name: str,
    team_codes: str,
    coach_email_domains: str,
    created_at: str,
    created_by: str,
) -> int:
    connection.execute("BEGIN IMMEDIATE")
    try:
        cursor = connection.execute(
            """
            INSERT INTO clubs (
                slug, namespace_slug, display_name, team_codes,
                coach_email_domains, is_default, created_at, updated_at, created_by
            ) VALUES (?, ?, ?, ?, ?, 0, ?, ?, ?)
            """,
            (
                slug,
                namespace_slug,
                display_name,
                team_codes,
                coach_email_domains,
                created_at,
                created_at,
                created_by,
            ),
        )
        provision_club_namespace(
            connection,
            namespace_slug,
            include_results_tables=True,
            include_hy3_tables=True,
        )
        connection.commit()
        return int(cursor.lastrowid)
    except Exception:
        connection.rollback()
        raise


def update_club(
    connection: sqlite3.Connection,
    club_id: int,
    *,
    slug: str,
    display_name: str,
    team_codes: str,
    coach_email_domains: str,
    updated_at: str,
) -> None:
    connection.execute("BEGIN IMMEDIATE")
    try:
        existing = connection.execute(
            "SELECT slug FROM clubs WHERE club_id = ?",
            (club_id,),
        ).fetchone()
        if existing is None:
            raise LookupError("Club not found.")
        previous_slug = str(existing[0])
        connection.execute(
            """
            UPDATE clubs
            SET slug = ?, display_name = ?, team_codes = ?,
                coach_email_domains = ?, updated_at = ?
            WHERE club_id = ?
            """,
            (
                slug,
                display_name,
                team_codes,
                coach_email_domains,
                updated_at,
                club_id,
            ),
        )
        if previous_slug != slug:
            connection.execute(
                "UPDATE coach_accounts SET club_slug = ? WHERE club_slug = ?",
                (slug, previous_slug),
            )
        connection.commit()
    except Exception:
        connection.rollback()
        raise


def delete_club(connection: sqlite3.Connection, club_id: int) -> dict[str, Any]:
    connection.execute("BEGIN IMMEDIATE")
    try:
        club = fetch_club(connection, club_id)
        if club is None:
            raise LookupError("Club not found.")
        if club.get("is_default"):
            raise ValueError("The primary club cannot be deleted.")
        account_count = int(
            connection.execute(
                "SELECT COUNT(*) FROM coach_accounts WHERE club_slug = ?",
                (str(club["slug"]),),
            ).fetchone()[0]
        )
        connection.execute(
            "DELETE FROM coach_password_resets WHERE coach_account_id IN "
            "(SELECT coach_account_id FROM coach_accounts WHERE club_slug = ?)",
            (str(club["slug"]),),
        )
        connection.execute(
            "DELETE FROM coach_email_verifications WHERE coach_account_id IN "
            "(SELECT coach_account_id FROM coach_accounts WHERE club_slug = ?)",
            (str(club["slug"]),),
        )
        connection.execute(
            "DELETE FROM coach_accounts WHERE club_slug = ?",
            (str(club["slug"]),),
        )
        connection.execute(
            """UPDATE main.import_jobs SET status='cancelled',lease_token=NULL,lease_until=NULL
            WHERE club_namespace=? AND status NOT IN ('completed','cancelled')""",
            (club["namespace_slug"],),
        )
        connection.execute(
            "UPDATE clubs SET retired_at=strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE club_id = ?",
            (club_id,),
        )
        connection.commit()
        return {**club, "deleted_account_count": account_count}
    except Exception:
        connection.rollback()
        raise


def fetch_current_club(connection: sqlite3.Connection) -> dict[str, Any]:
    row = connection.execute(
        "SELECT * FROM clubs WHERE club_id = (SELECT club_id FROM temp.current_club) AND retired_at IS NULL"
    ).fetchone()
    if row is None:
        raise LookupError("Club not found.")
    return dict(row)


def save_club_access_settings(connection, *, team_codes, coach_email_domains, updated_at):
    connection.execute(
        """UPDATE clubs SET team_codes = ?, coach_email_domains = ?, updated_at = ?
           WHERE club_id = (SELECT club_id FROM temp.current_club)""",
        (team_codes, coach_email_domains, updated_at),
    )
