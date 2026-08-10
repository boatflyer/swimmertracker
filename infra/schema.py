from __future__ import annotations

import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from shared.season import course_type, roster_season_label

from .migrations import get_schema_version, read_schema_version, run_migrations


LATEST_SCHEMA_VERSION = 20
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
    if current_version not in {0, SUPPORTED_UPGRADE_VERSION, 18, LATEST_SCHEMA_VERSION - 1}:
        raise RuntimeError(
            f"Unsupported database schema version {current_version}; expected a fresh database or version 17, 18, or 19."
        )

    initialize_control_schema(connection)
    _validate_legacy_tables_empty(connection)
    _upgrade_tenant_course_season_rosters(connection)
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


def _quote_identifier(value: str) -> str:
    return '"' + value.replace('"', '""') + '"'


def _upgrade_tenant_course_season_rosters(connection: sqlite3.Connection) -> None:
    table_names = [
        str(row[0])
        for row in connection.execute(
            """
            SELECT name
            FROM sqlite_master
            WHERE type = 'table' AND name LIKE 'club_%__team_rosters'
            ORDER BY name
            """
        ).fetchall()
    ]
    timestamp = datetime.now(UTC).isoformat()
    for table_name in table_names:
        prefix = table_name.removesuffix("team_rosters")
        members_table = f"{prefix}team_roster_members"
        results_table = f"{prefix}results"
        swimmers_table = f"{prefix}swimmers"
        planned_meets_table = f"{prefix}planned_meets"
        entries_table = f"{prefix}planned_meet_entries"
        existing_tables = {
            str(row[0])
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
        columns = {
            str(row[1])
            for row in connection.execute(
                f"PRAGMA table_info({_quote_identifier(table_name)})"
            ).fetchall()
        }
        quoted_rosters = _quote_identifier(table_name)
        quoted_members = _quote_identifier(members_table)
        connection.execute("BEGIN IMMEDIATE")
        try:
            if "course_type" not in columns:
                old_table = f"{table_name}__version_19"
                quoted_old = _quote_identifier(old_table)
                connection.execute(f"ALTER TABLE {quoted_rosters} RENAME TO {quoted_old}")
                connection.execute(
                    f"""
                    CREATE TABLE {quoted_rosters} (
                        team_roster_id INTEGER PRIMARY KEY AUTOINCREMENT,
                        name TEXT NOT NULL,
                        roster_kind TEXT NOT NULL,
                        season_id INTEGER,
                        course_type TEXT,
                        owner_only INTEGER NOT NULL DEFAULT 0,
                        created_at TEXT NOT NULL,
                        created_by TEXT NOT NULL,
                        updated_at TEXT NOT NULL,
                        updated_by TEXT NOT NULL,
                        CHECK (roster_kind IN ('seasonal', 'archive')),
                        CHECK (course_type IS NULL OR course_type IN ('short', 'long'))
                    )
                    """
                )
                old_rows = connection.execute(
                    f"SELECT * FROM {quoted_old} ORDER BY team_roster_id"
                ).fetchall()
                for row in old_rows:
                    roster_kind = str(row["roster_kind"])
                    season_id = row["season_id"]
                    roster_course_type = course_type(row["default_course"]) if roster_kind == "seasonal" else None
                    name = (
                        roster_season_label(int(season_id), roster_course_type)
                        if roster_kind == "seasonal" and season_id is not None
                        else str(row["name"])
                    )
                    connection.execute(
                        f"""
                        INSERT INTO {quoted_rosters} (
                            team_roster_id, name, roster_kind, season_id, course_type,
                            owner_only, created_at, created_by, updated_at, updated_by
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            int(row["team_roster_id"]), name, roster_kind, season_id,
                            roster_course_type, int(row["owner_only"]), row["created_at"],
                            row["created_by"], row["updated_at"], row["updated_by"],
                        ),
                    )
                connection.execute(f"DROP TABLE {quoted_old}")

            pairs: set[tuple[int, str]] = set()
            if results_table in existing_tables:
                for row in connection.execute(
                    f"""
                    SELECT DISTINCT season_id,
                           CASE WHEN event_course = 'L' THEN 'long' ELSE 'short' END
                    FROM {_quote_identifier(results_table)}
                    WHERE season_id IS NOT NULL AND event_course IN ('Y', 'S', 'L')
                    """
                ).fetchall():
                    pairs.add((int(row[0]), str(row[1])))
            if planned_meets_table in existing_tables:
                for row in connection.execute(
                    f"""
                    SELECT DISTINCT season_id,
                           CASE WHEN course = 'L' THEN 'long' ELSE 'short' END
                    FROM {_quote_identifier(planned_meets_table)}
                    WHERE season_id IS NOT NULL AND course IN ('Y', 'S', 'L')
                    """
                ).fetchall():
                    pairs.add((int(row[0]), str(row[1])))

            for season_id, roster_course_type in sorted(pairs):
                existing = connection.execute(
                    f"""
                    SELECT team_roster_id FROM {quoted_rosters}
                    WHERE roster_kind = 'seasonal' AND season_id = ? AND course_type = ?
                    """,
                    (season_id, roster_course_type),
                ).fetchone()
                if existing is None:
                    connection.execute(
                        f"""
                        INSERT INTO {quoted_rosters} (
                            name, roster_kind, season_id, course_type, owner_only,
                            created_at, created_by, updated_at, updated_by
                        ) VALUES (?, 'seasonal', ?, ?, 0, ?, 'migration-020', ?, 'migration-020')
                        """,
                        (
                            roster_season_label(season_id, roster_course_type),
                            season_id,
                            roster_course_type,
                            timestamp,
                            timestamp,
                        ),
                    )
                    existing = connection.execute(
                        f"""
                        SELECT team_roster_id FROM {quoted_rosters}
                        WHERE roster_kind = 'seasonal' AND season_id = ? AND course_type = ?
                        """,
                        (season_id, roster_course_type),
                    ).fetchone()
                roster_id = int(existing[0])
                member_ids: set[int] = set()
                if results_table in existing_tables:
                    rows = connection.execute(
                        f"""
                        SELECT DISTINCT swimmer_id
                        FROM {_quote_identifier(results_table)}
                        WHERE season_id = ?
                          AND CASE WHEN event_course = 'L' THEN 'long' ELSE 'short' END = ?
                        """,
                        (season_id, roster_course_type),
                    ).fetchall()
                    member_ids.update(int(row[0]) for row in rows)
                if planned_meets_table in existing_tables and entries_table in existing_tables:
                    rows = connection.execute(
                        f"""
                        SELECT DISTINCT entry.swimmer_id
                        FROM {_quote_identifier(entries_table)} entry
                        JOIN {_quote_identifier(planned_meets_table)} meet
                          ON meet.planned_meet_id = entry.planned_meet_id
                        WHERE meet.season_id = ?
                          AND CASE WHEN meet.course = 'L' THEN 'long' ELSE 'short' END = ?
                        """,
                        (season_id, roster_course_type),
                    ).fetchall()
                    member_ids.update(int(row[0]) for row in rows)
                if members_table in existing_tables and swimmers_table in existing_tables:
                    for swimmer_id in member_ids:
                        connection.execute(
                            f"""
                            INSERT OR IGNORE INTO {quoted_members} (
                                team_roster_id, swimmer_id, added_at, added_by, updated_at, updated_by
                            )
                            SELECT ?, swimmer_id, ?, 'migration-020', ?, 'migration-020'
                            FROM {_quote_identifier(swimmers_table)}
                            WHERE swimmer_id = ?
                            """,
                            (roster_id, timestamp, timestamp, swimmer_id),
                        )
            connection.commit()
        except Exception:
            connection.rollback()
            raise
