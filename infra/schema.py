from __future__ import annotations

import sqlite3
from pathlib import Path

from .migrations import get_schema_version, read_schema_version, run_migrations


LATEST_SCHEMA_VERSION = 19
SUPPORTED_UPGRADE_VERSION = 17
MIGRATIONS_DIR = Path(__file__).resolve().parents[1] / "migrations" / "results"
TENANT_TABLES = (
    "swimmers",
    "swimmer_meets",
    "results",
    "swimmer_identity_profiles",
    "swimmer_identity_aliases",
    "import_runs",
    "planned_meets",
    "planned_meet_events",
    "planned_meet_entries",
    "planned_meet_result_links",
    "share_links",
    "team_rosters",
    "team_roster_members",
    "hy3_imports",
    "hy3_members",
    "hy3_swimmer_records",
)


def initialize_control_schema(connection: sqlite3.Connection) -> None:
    connection.executescript(
        """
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
            email_verified_at TEXT,
            UNIQUE(email, club_slug)
        );
        CREATE INDEX IF NOT EXISTS idx_coach_accounts_club_email
        ON coach_accounts (club_slug, email);
        CREATE INDEX IF NOT EXISTS idx_coach_accounts_role
        ON coach_accounts (role);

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

        CREATE TABLE IF NOT EXISTS clubs (
            club_id INTEGER PRIMARY KEY AUTOINCREMENT,
            slug TEXT NOT NULL UNIQUE,
            namespace_slug TEXT NOT NULL UNIQUE,
            display_name TEXT NOT NULL,
            team_codes TEXT NOT NULL DEFAULT '',
            coach_email_domains TEXT NOT NULL DEFAULT '',
            is_default INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            created_by TEXT NOT NULL
        );
        CREATE UNIQUE INDEX IF NOT EXISTS idx_clubs_one_default
        ON clubs (is_default) WHERE is_default = 1;

        CREATE TABLE IF NOT EXISTS audit_logs (
            audit_log_id INTEGER PRIMARY KEY AUTOINCREMENT,
            occurred_at TEXT NOT NULL,
            level TEXT NOT NULL,
            category TEXT NOT NULL,
            action TEXT NOT NULL,
            description TEXT NOT NULL,
            club_slug TEXT,
            actor_type TEXT NOT NULL,
            actor_id TEXT,
            actor_email TEXT,
            ip_address TEXT,
            user_agent TEXT,
            request_id TEXT,
            method TEXT,
            path TEXT,
            status_code INTEGER,
            metadata_json TEXT NOT NULL DEFAULT '{}',
            exception_type TEXT,
            traceback_text TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_audit_logs_occurred_at
        ON audit_logs (occurred_at DESC);
        CREATE INDEX IF NOT EXISTS idx_audit_logs_level_time
        ON audit_logs (level, occurred_at DESC);
        CREATE INDEX IF NOT EXISTS idx_audit_logs_club_time
        ON audit_logs (club_slug, occurred_at DESC);
        CREATE INDEX IF NOT EXISTS idx_audit_logs_action_time
        ON audit_logs (action, occurred_at DESC);
        """
    )
    connection.commit()


def assert_schema_current(connection: sqlite3.Connection) -> None:
    version = read_schema_version(connection)
    if version != LATEST_SCHEMA_VERSION:
        raise RuntimeError(
            f"Database schema is version {version}; run swimresults-migrate to install version {LATEST_SCHEMA_VERSION}."
        )


def _validate_legacy_tables_empty(connection: sqlite3.Connection) -> None:
    existing = {
        str(row[0])
        for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
    }
    populated = []
    for table_name in TENANT_TABLES:
        if table_name not in existing:
            continue
        count = int(connection.execute(f'SELECT COUNT(*) FROM "{table_name}"').fetchone()[0])
        if count:
            populated.append(f"{table_name} ({count})")
    if populated:
        raise RuntimeError(
            "Legacy bare tenant tables still contain data: " + ", ".join(populated)
        )


def migrate_database(connection: sqlite3.Connection) -> int:
    current_version = get_schema_version(connection)
    if current_version == LATEST_SCHEMA_VERSION:
        initialize_control_schema(connection)
        _materialize_tenant_rosters(connection)
        return 0
    if current_version not in {0, SUPPORTED_UPGRADE_VERSION, LATEST_SCHEMA_VERSION - 1}:
        raise RuntimeError(
            f"Unsupported database schema version {current_version}; expected a fresh database or version {SUPPORTED_UPGRADE_VERSION} or {LATEST_SCHEMA_VERSION - 1}."
        )

    initialize_control_schema(connection)
    _validate_legacy_tables_empty(connection)
    applied = run_migrations(connection, MIGRATIONS_DIR)
    assert_schema_current(connection)
    _materialize_tenant_rosters(connection)
    return applied


def _materialize_tenant_rosters(connection: sqlite3.Connection) -> None:
    """Install the new tenant tables and system Archive for known clubs."""
    from .club_namespace import install_club_namespace

    rows = connection.execute("SELECT namespace_slug FROM clubs ORDER BY club_id").fetchall()
    for row in rows:
        install_club_namespace(
            connection,
            str(row[0]),
            include_results_tables=True,
            include_hy3_tables=True,
        )
