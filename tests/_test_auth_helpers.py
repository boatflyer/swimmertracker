"""Shared test helpers for setting up authenticated coach/admin sessions
after the env-based override login was removed."""

from __future__ import annotations

import sqlite3
from pathlib import Path


def insert_coach_account(
    db_path: Path,
    *,
    email: str = "example@example.com",
    password_hash: str,
    club_slug: str = "fmc",
    is_active: int = 1,
    role: str = "coach",
    approved_at: str | None = "2026-04-26T00:00:00+00:00",
    scope_can_view: int = 1,
    scope_can_share: int = 1,
    scope_can_upload: int = 1,
    scope_can_manage_meets: int = 1,
    scope_gender: str = "",
    scope_age_group: str = "",
    email_verified_at: str | None = None,
) -> None:
    """Insert an active coach account row directly into the DB so tests can
    log in via the regular coach login flow (POST /login)."""
    from swimresults.platform.database import connect_results_db

    bootstrap = connect_results_db(db_path)
    bootstrap.close()

    connection = sqlite3.connect(db_path)
    try:
        connection.execute(
            """
            INSERT OR REPLACE INTO coach_accounts (
                email, club_slug, password_hash, created_at, approved_at,
                is_active, role, scope_can_view, scope_can_share,
                scope_can_upload, scope_can_manage_meets, scope_gender,
                scope_age_group, email_verified_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                email.strip().lower(),
                club_slug.strip().lower(),
                password_hash,
                "2026-04-26T00:00:00+00:00",
                approved_at,
                is_active,
                role,
                scope_can_view,
                scope_can_share,
                scope_can_upload,
                scope_can_manage_meets,
                scope_gender,
                scope_age_group,
                email_verified_at,
            ),
        )
        connection.commit()
    finally:
        connection.close()


def write_admin_login_file(path: Path, *, email: str, password_hash: str) -> None:
    """Write a `mylogin.txt`-style file for tests that exercise admin login."""
    path.write_text(f"{email.strip().lower()}:{password_hash}\n", encoding="utf-8")
