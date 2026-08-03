from __future__ import annotations

import sqlite3
from datetime import datetime
from typing import Any


def init_auth_db(connection: sqlite3.Connection) -> None:
    connection.executescript(
        """
        CREATE TABLE IF NOT EXISTS share_links (
            share_link_id INTEGER PRIMARY KEY AUTOINCREMENT,
            token_hash TEXT UNIQUE NOT NULL,
            token_plaintext TEXT,
            label TEXT NOT NULL,
            created_by TEXT NOT NULL,
            created_at TEXT NOT NULL,
            expires_at TEXT NOT NULL,
            last_used_at TEXT,
            share_scope TEXT NOT NULL DEFAULT 'results_page',
            allowed_season_id INTEGER,
            allowed_gender TEXT,
            allowed_age_group TEXT,
            revoked_at TEXT
        );

        CREATE INDEX IF NOT EXISTS idx_share_links_expires
        ON share_links (expires_at);

        CREATE TABLE IF NOT EXISTS coach_accounts (
            coach_account_id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT NOT NULL,
            club_slug TEXT NOT NULL,
            password_hash TEXT NOT NULL,
            created_at TEXT NOT NULL,
            approved_at TEXT,
            is_active INTEGER NOT NULL DEFAULT 0,
            scope_can_view INTEGER NOT NULL DEFAULT 1,
            scope_can_share INTEGER NOT NULL DEFAULT 1,
            scope_can_upload INTEGER NOT NULL DEFAULT 1,
            scope_can_manage_meets INTEGER NOT NULL DEFAULT 1,
            scope_gender TEXT NOT NULL DEFAULT '',
            scope_age_group TEXT NOT NULL DEFAULT '',
            role TEXT NOT NULL DEFAULT 'coach',
            UNIQUE(email, club_slug)
        );

        CREATE INDEX IF NOT EXISTS idx_coach_accounts_club_email
        ON coach_accounts (club_slug, email);

        CREATE TABLE IF NOT EXISTS coach_email_verifications (
            verification_id INTEGER PRIMARY KEY AUTOINCREMENT,
            coach_account_id INTEGER NOT NULL,
            token_hash TEXT UNIQUE NOT NULL,
            created_at TEXT NOT NULL,
            expires_at TEXT NOT NULL,
            consumed_at TEXT,
            FOREIGN KEY (coach_account_id) REFERENCES coach_accounts(coach_account_id)
        );

        CREATE INDEX IF NOT EXISTS idx_coach_email_verifications_account
        ON coach_email_verifications (coach_account_id);

        CREATE TABLE IF NOT EXISTS coach_password_resets (
            reset_id INTEGER PRIMARY KEY AUTOINCREMENT,
            coach_account_id INTEGER NOT NULL,
            token_hash TEXT UNIQUE NOT NULL,
            created_at TEXT NOT NULL,
            expires_at TEXT NOT NULL,
            consumed_at TEXT,
            FOREIGN KEY (coach_account_id) REFERENCES coach_accounts(coach_account_id)
        );

        CREATE INDEX IF NOT EXISTS idx_coach_password_resets_account
        ON coach_password_resets (coach_account_id);
        """
    )
    columns = {row[1] for row in connection.execute("PRAGMA table_info(coach_accounts)").fetchall()}
    if "role" in columns:
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_coach_accounts_role ON coach_accounts (role)"
        )
    if "email_verified_at" not in columns:
        connection.execute("ALTER TABLE coach_accounts ADD COLUMN email_verified_at TEXT")
    if "scope_can_manage_meets" not in columns:
        connection.execute(
            "ALTER TABLE coach_accounts ADD COLUMN scope_can_manage_meets INTEGER NOT NULL DEFAULT 1"
        )
    connection.commit()


def fetch_coach_account_by_email(
    connection: sqlite3.Connection,
    *,
    email: str,
    club_slug: str,
) -> dict[str, Any] | None:
    row = connection.execute(
        """
        SELECT
            coach_account_id,
            email,
            club_slug,
            password_hash,
            created_at,
            approved_at,
            is_active,
                        scope_can_view,
                        scope_can_share,
                        scope_can_upload,
                        scope_can_manage_meets,
                        scope_gender,
                        scope_age_group,
            role,
            email_verified_at
        FROM coach_accounts
        WHERE email = ?
          AND club_slug = ?
        """,
        (email.strip().lower(), club_slug.strip().lower()),
    ).fetchone()
    return dict(row) if row else None


def fetch_coach_account_by_id(
    connection: sqlite3.Connection,
    coach_account_id: int,
) -> dict[str, Any] | None:
    row = connection.execute(
        """
        SELECT
            coach_account_id,
            email,
            club_slug,
            password_hash,
            created_at,
            approved_at,
            is_active,
            scope_can_view,
            scope_can_share,
            scope_can_upload,
            scope_can_manage_meets,
            scope_gender,
            scope_age_group,
            role,
            email_verified_at
        FROM coach_accounts
        WHERE coach_account_id = ?
        """,
        (coach_account_id,),
    ).fetchone()
    return dict(row) if row else None


def list_coach_accounts(connection: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = connection.execute(
        """
        SELECT
            coach_account_id,
            email,
            club_slug,
            created_at,
            approved_at,
            is_active,
            scope_can_view,
            scope_can_share,
            scope_can_upload,
            scope_can_manage_meets,
            scope_gender,
            scope_age_group,
            role,
            email_verified_at
        FROM coach_accounts
        ORDER BY
            CASE role WHEN 'owner' THEN 2 WHEN 'admin' THEN 1 ELSE 0 END DESC,
            club_slug ASC,
            is_active ASC,
            created_at DESC
        """
    ).fetchall()
    return [dict(row) for row in rows]


def list_coach_accounts_by_club(
    connection: sqlite3.Connection,
    *,
    club_slug: str,
) -> list[dict[str, Any]]:
    rows = connection.execute(
        """
        SELECT
            coach_account_id,
            email,
            club_slug,
            created_at,
            approved_at,
            is_active,
            scope_can_view,
            scope_can_share,
            scope_can_upload,
            scope_can_manage_meets,
            scope_gender,
            scope_age_group,
            role,
            email_verified_at
        FROM coach_accounts
        WHERE club_slug = ?
        ORDER BY
            CASE role WHEN 'owner' THEN 2 WHEN 'admin' THEN 1 ELSE 0 END DESC,
            is_active ASC,
            created_at DESC
        """,
        (club_slug.strip().lower(),),
    ).fetchall()
    return [dict(row) for row in rows]


def upsert_owner_account(
    connection: sqlite3.Connection,
    *,
    email: str,
    password_hash: str,
    club_slug: str,
    created_at: str,
    approved_at: str,
) -> int:
    """Idempotently materialize an owner account from bootstrap admin login."""
    connection.execute("BEGIN IMMEDIATE")
    try:
        existing = connection.execute(
            "SELECT coach_account_id FROM coach_accounts WHERE email = ? AND club_slug = ?",
            (email.strip().lower(), club_slug.strip().lower()),
        ).fetchone()
        if existing is None:
            cursor = connection.execute(
                """
                INSERT INTO coach_accounts (
                    email, club_slug, password_hash, created_at, approved_at,
                    is_active, role
                ) VALUES (?, ?, ?, ?, ?, 1, 'owner')
                """,
                (
                    email.strip().lower(),
                    club_slug.strip().lower(),
                    password_hash,
                    created_at,
                    approved_at,
                ),
            )
            account_id = int(cursor.lastrowid)
        else:
            account_id = int(existing[0])
            connection.execute(
                """
                UPDATE coach_accounts
                SET is_active = 1, role = 'owner',
                    approved_at = COALESCE(approved_at, ?),
                    password_hash = ?
                WHERE coach_account_id = ?
                """,
                (approved_at, password_hash, account_id),
            )
        connection.commit()
        return account_id
    except Exception:
        connection.rollback()
        raise


def set_coach_account_owner(
    connection: sqlite3.Connection,
    coach_account_id: int,
    *,
    is_owner: bool,
) -> None:
    connection.execute("BEGIN IMMEDIATE")
    try:
        connection.execute(
            "UPDATE coach_accounts SET role = ? WHERE coach_account_id = ?",
            ("owner" if is_owner else "admin", coach_account_id),
        )
        connection.commit()
    except Exception:
        connection.rollback()
        raise


def set_coach_account_active(
    connection: sqlite3.Connection,
    coach_account_id: int,
    *,
    is_active: bool,
    approved_at: str | None,
) -> None:
    connection.execute("BEGIN IMMEDIATE")
    try:
        connection.execute(
            "UPDATE coach_accounts SET is_active = ?, approved_at = COALESCE(?, approved_at) "
            "WHERE coach_account_id = ?",
            (1 if is_active else 0, approved_at, coach_account_id),
        )
        connection.commit()
    except Exception:
        connection.rollback()
        raise


def set_coach_account_admin(
    connection: sqlite3.Connection,
    coach_account_id: int,
    *,
    is_admin: bool,
) -> None:
    connection.execute("BEGIN IMMEDIATE")
    try:
        connection.execute(
            "UPDATE coach_accounts SET role = ? WHERE coach_account_id = ?",
            ("admin" if is_admin else "coach", coach_account_id),
        )
        connection.commit()
    except Exception:
        connection.rollback()
        raise


def set_coach_account_role(
    connection: sqlite3.Connection,
    coach_account_id: int,
    *,
    role: str,
) -> None:
    normalized = role.strip().lower()
    if normalized not in {"coach", "admin", "owner"}:
        raise ValueError(f"Unsupported role: {role!r}")
    connection.execute("BEGIN IMMEDIATE")
    try:
        connection.execute(
            "UPDATE coach_accounts SET role = ? WHERE coach_account_id = ?",
            (normalized, coach_account_id),
        )
        connection.commit()
    except Exception:
        connection.rollback()
        raise


def set_coach_account_scope(
    connection: sqlite3.Connection,
    coach_account_id: int,
    *,
    can_view: bool,
    can_share: bool,
    can_upload: bool,
    can_manage_meets: bool,
    allowed_gender: str,
    allowed_age_group: str,
) -> None:
    normalized_gender = allowed_gender.strip().upper()
    if normalized_gender not in {"", "M", "F"}:
        raise ValueError(f"Unsupported scope gender: {allowed_gender!r}")
    normalized_age_group = allowed_age_group.strip()
    connection.execute("BEGIN IMMEDIATE")
    try:
        connection.execute(
            """
            UPDATE coach_accounts
            SET
                scope_can_view = ?,
                scope_can_share = ?,
                scope_can_upload = ?,
                scope_can_manage_meets = ?,
                scope_gender = ?,
                scope_age_group = ?
            WHERE coach_account_id = ?
            """,
            (
                1 if can_view else 0,
                1 if can_share else 0,
                1 if can_upload else 0,
                1 if can_manage_meets else 0,
                normalized_gender,
                normalized_age_group,
                coach_account_id,
            ),
        )
        connection.commit()
    except Exception:
        connection.rollback()
        raise


def delete_coach_account(
    connection: sqlite3.Connection,
    coach_account_id: int,
) -> None:
    connection.execute("BEGIN IMMEDIATE")
    try:
        connection.execute(
            "DELETE FROM coach_password_resets WHERE coach_account_id = ?",
            (coach_account_id,),
        )
        connection.execute(
            "DELETE FROM coach_email_verifications WHERE coach_account_id = ?",
            (coach_account_id,),
        )
        connection.execute(
            "DELETE FROM coach_accounts WHERE coach_account_id = ?",
            (coach_account_id,),
        )
        connection.commit()
    except Exception:
        connection.rollback()
        raise


def create_password_reset_token(
    connection: sqlite3.Connection,
    *,
    coach_account_id: int,
    token_hash: str,
    created_at: str,
    expires_at: str,
) -> int:
    connection.execute("BEGIN IMMEDIATE")
    try:
        connection.execute(
            "DELETE FROM coach_password_resets WHERE coach_account_id = ? AND consumed_at IS NULL",
            (coach_account_id,),
        )
        connection.execute(
            """
            INSERT INTO coach_password_resets (
                coach_account_id, token_hash, created_at, expires_at
            ) VALUES (?, ?, ?, ?)
            """,
            (coach_account_id, token_hash, created_at, expires_at),
        )
        row = connection.execute(
            "SELECT reset_id FROM coach_password_resets WHERE token_hash = ?",
            (token_hash,),
        ).fetchone()
        if row is None:
            raise RuntimeError("Password reset token was not saved.")
        connection.commit()
        return int(row[0])
    except Exception:
        connection.rollback()
        raise


def fetch_password_reset_token(
    connection: sqlite3.Connection,
    *,
    token_hash: str,
    club_slug: str,
) -> dict[str, Any] | None:
    row = connection.execute(
        """
        SELECT
            reset.reset_id,
            reset.coach_account_id,
            reset.expires_at,
            account.email,
            account.club_slug
        FROM coach_password_resets reset
        JOIN coach_accounts account
          ON account.coach_account_id = reset.coach_account_id
        WHERE reset.token_hash = ?
          AND reset.consumed_at IS NULL
          AND account.club_slug = ?
        """,
        (token_hash, club_slug.strip().lower()),
    ).fetchone()
    return dict(row) if row else None


def reset_password_with_token(
    connection: sqlite3.Connection,
    *,
    token_hash: str,
    club_slug: str,
    password_hash: str,
    reset_at: str,
) -> dict[str, Any] | None:
    def fetch_candidate() -> dict[str, Any] | None:
        return fetch_password_reset_token(
            connection,
            token_hash=token_hash,
            club_slug=club_slug,
        )

    def expired(record: dict[str, Any]) -> bool:
        try:
            expires_at = datetime.fromisoformat(str(record["expires_at"]).replace("Z", "+00:00"))
            now = datetime.fromisoformat(reset_at.replace("Z", "+00:00"))
            return expires_at <= now
        except (TypeError, ValueError):
            return True

    candidate = fetch_candidate()
    if candidate is None or expired(candidate):
        return None

    connection.execute("BEGIN IMMEDIATE")
    try:
        record = fetch_candidate()
        if record is None or expired(record):
            connection.rollback()
            return None
        account_id = int(record["coach_account_id"])
        connection.execute(
            "UPDATE coach_accounts SET password_hash = ? WHERE coach_account_id = ?",
            (password_hash, account_id),
        )
        connection.execute(
            "UPDATE coach_password_resets SET consumed_at = ? "
            "WHERE coach_account_id = ? AND consumed_at IS NULL",
            (reset_at, account_id),
        )
        connection.commit()
        return record
    except Exception:
        connection.rollback()
        raise


def mark_coach_email_verified(
    connection: sqlite3.Connection,
    coach_account_id: int,
    *,
    verified_at: str,
) -> None:
    connection.execute("BEGIN IMMEDIATE")
    try:
        connection.execute(
            "UPDATE coach_accounts "
            "SET email_verified_at = COALESCE(email_verified_at, ?) "
            "WHERE coach_account_id = ?",
            (verified_at, coach_account_id),
        )
        connection.commit()
    except Exception:
        connection.rollback()
        raise


def create_email_verification_token(
    connection: sqlite3.Connection,
    *,
    coach_account_id: int,
    token_hash: str,
    created_at: str,
    expires_at: str,
) -> int:
    connection.execute("BEGIN IMMEDIATE")
    try:
        cursor = connection.execute(
            """
            INSERT INTO coach_email_verifications (
                coach_account_id, token_hash, created_at, expires_at
            ) VALUES (?, ?, ?, ?)
            """,
            (coach_account_id, token_hash, created_at, expires_at),
        )
        connection.commit()
        return int(cursor.lastrowid)
    except Exception:
        connection.rollback()
        raise


def consume_email_verification_token(
    connection: sqlite3.Connection,
    *,
    token_hash: str,
    consumed_at: str,
    club_slug: str,
) -> dict[str, Any] | None:
    def fetch_candidate() -> dict[str, Any] | None:
        row = connection.execute(
            """
            SELECT
                verification.verification_id,
                verification.coach_account_id,
                verification.expires_at,
                verification.consumed_at,
                account.club_slug
            FROM coach_email_verifications verification
            JOIN coach_accounts account
              ON account.coach_account_id = verification.coach_account_id
            WHERE verification.token_hash = ?
              AND verification.consumed_at IS NULL
              AND account.club_slug = ?
            """,
            (token_hash, club_slug.strip().lower()),
        ).fetchone()
        return dict(row) if row else None

    def is_expired(record: dict[str, Any]) -> bool:
        try:
            expires_at = datetime.fromisoformat(str(record["expires_at"]).replace("Z", "+00:00"))
            now = datetime.fromisoformat(consumed_at.replace("Z", "+00:00"))
        except (TypeError, ValueError):
            return True
        try:
            return expires_at <= now
        except TypeError:
            return True

    candidate = fetch_candidate()
    if candidate is None or is_expired(candidate):
        return None

    connection.execute("BEGIN IMMEDIATE")
    try:
        record = fetch_candidate()
        if record is None or is_expired(record):
            connection.rollback()
            return None
        connection.execute(
            "UPDATE coach_email_verifications SET consumed_at = ? WHERE verification_id = ?",
            (consumed_at, int(record["verification_id"])),
        )
        connection.commit()
        return record
    except Exception:
        connection.rollback()
        raise


def create_coach_account(
    connection: sqlite3.Connection,
    *,
    email: str,
    club_slug: str,
    password_hash: str,
    created_at: str,
    approved_at: str | None = None,
) -> int:
    # New self-service coach signups land inactive (`is_active=0`) until an
    # admin manually approves them. Login (`fetch_coach_account_by_email` →
    # `bool(account.get("is_active"))`) skips inactive rows, so an unapproved
    # account cannot authenticate even with the right password.
    is_active = 1 if approved_at else 0
    connection.execute("BEGIN IMMEDIATE")
    try:
        cursor = connection.execute(
            """
            INSERT INTO coach_accounts (
                email,
                club_slug,
                password_hash,
                created_at,
                approved_at,
                is_active
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (email.strip().lower(), club_slug.strip().lower(), password_hash, created_at, approved_at, is_active),
        )
        connection.commit()
        return int(cursor.lastrowid)
    except Exception:
        connection.rollback()
        raise


def fetch_share_link_by_id(connection: sqlite3.Connection, share_link_id: int) -> dict[str, Any] | None:
    row = connection.execute(
        """
        SELECT
            share_link_id,
            token_hash,
            token_plaintext,
            label,
            created_by,
            created_at,
            expires_at,
            last_used_at,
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
            token_plaintext,
            label,
            created_by,
            created_at,
            expires_at,
            last_used_at,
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
            "UPDATE share_links SET last_used_at = ? WHERE share_link_id = ?",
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
    token_plaintext: str | None,
    label: str,
    created_by: str,
    created_at: str,
    expires_at: str,
    share_scope: str,
    allowed_season_id: int | None,
    allowed_gender: str,
    allowed_age_group: str,
) -> int:
    connection.execute("BEGIN IMMEDIATE")
    try:
        connection.execute(
            """
            INSERT INTO share_links (
                token_hash,
                token_plaintext,
                label,
                created_by,
                created_at,
                expires_at,
                share_scope,
                allowed_season_id,
                allowed_gender,
                allowed_age_group
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                token_hash,
                token_plaintext,
                label,
                created_by,
                created_at,
                expires_at,
                share_scope,
                allowed_season_id,
                allowed_gender,
                allowed_age_group,
            ),
        )
        row = connection.execute(
            "SELECT share_link_id FROM share_links WHERE token_hash = ?",
            (token_hash,),
        ).fetchone()
        if row is None:
            raise RuntimeError("The access link was saved but could not be reopened.")
        connection.commit()
        return int(row["share_link_id"])
    except Exception:
        connection.rollback()
        raise


def list_share_links(connection: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = connection.execute(
        """
        SELECT
            share_link_id,
            token_plaintext,
            label,
            created_by,
            created_at,
            expires_at,
            last_used_at,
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
