from __future__ import annotations

import json
import sqlite3
from datetime import UTC, date, datetime
from pathlib import Path

from swimresults.shared.season import (
    SEASON_EPOCH_YEAR,
    course_type,
    roster_season_label,
)
from swimresults.shared.time_utils import age_on_date

from swimresults.platform.migrations import (
    get_schema_version,
    migration_label,
    migration_label_for_version,
    migration_files,
    read_schema_version,
    run_migrations,
)


from swimresults.shared.paths import (
    MIGRATIONS_DIR,
    RESOURCES_DIR,
    DEFAULT_STANDARDS_DB_PATH,
)

_RELEASE_MIGRATIONS = tuple(migration_files(MIGRATIONS_DIR))
_EXPECTED_MIGRATION_SEQUENCE = tuple(version for version, _ in _RELEASE_MIGRATIONS)
_RELEASE_LABELS = {version: migration_label(path) for version, path in _RELEASE_MIGRATIONS}
LATEST_SCHEMA_VERSION = _EXPECTED_MIGRATION_SEQUENCE[-1]
LATEST_SCHEMA_LABEL = _RELEASE_LABELS[LATEST_SCHEMA_VERSION]
SUPPORTED_UPGRADE_VERSION = 17
TENANT_TABLES = (
    "swimmers",
    "swimmer_meets",
    "results",
    "swimmer_identity_profiles",
    "swimmer_identity_aliases",
    "import_runs",
    "import_result_evidence",
    "planned_meets",
    "planned_meet_entries",
    "planned_meet_result_links",
    "imported_meet_event_eligibility",
    "share_links",
    "team_rosters",
    "team_roster_members",
    "hy3_imports",
    "hy3_members",
    "hy3_swimmer_records",
)


def _run_schema_migrations(
    connection: sqlite3.Connection, *, restore_namespace: str | None = None
) -> int:
    if restore_namespace is None:
        row = None
        has_namespace = connection.execute(
            "SELECT 1 FROM sqlite_temp_master WHERE type='view' AND name='current_club'"
        ).fetchone()
        if has_namespace:
            row = connection.execute(
                """
                SELECT club.namespace_slug
                FROM temp.current_club current
                JOIN main.clubs club ON club.club_id = current.club_id
                LIMIT 1
                """
            ).fetchone()
        restore_namespace = str(row[0]) if row else None
    if restore_namespace is None:
        return run_migrations(connection, MIGRATIONS_DIR)

    from swimresults.platform.club_namespace import (
        clear_club_namespace,
        install_club_namespace,
    )

    clear_club_namespace(connection)
    try:
        applied = run_migrations(connection, MIGRATIONS_DIR)
    finally:
        install_club_namespace(
            connection,
            restore_namespace,
            include_results_tables=True,
            include_hy3_tables=True,
        )
    return applied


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
        label = _RELEASE_LABELS.get(version, f"legacy-{version}")
        raise RuntimeError(
            f"Database schema is {label} (ledger {version}); run swimresults-migrate "
            f"to install {LATEST_SCHEMA_LABEL} (ledger {LATEST_SCHEMA_VERSION})."
        )
    applied = tuple(
        int(row[0])
        for row in connection.execute(
            "SELECT version FROM schema_version WHERE version >= 17 ORDER BY version"
        )
    )
    if applied != _EXPECTED_MIGRATION_SEQUENCE:
        raise RuntimeError("Database migration ledger is incomplete or duplicated.")


def _validate_legacy_tables_empty(connection: sqlite3.Connection) -> None:
    existing = {
        str(row[0])
        for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
        ).fetchall()
    }
    populated = []
    for table_name in TENANT_TABLES:
        if table_name not in existing:
            continue
        count = int(
            connection.execute(f'SELECT COUNT(*) FROM "{table_name}"').fetchone()[0]
        )
        if count:
            populated.append(f"{table_name} ({count})")
    if populated:
        raise RuntimeError(
            "Legacy bare tenant tables still contain data: " + ", ".join(populated)
        )


def migrate_database(
    connection: sqlite3.Connection, *, standards_path: Path | None = None
) -> int:
    current_version = get_schema_version(connection)
    if current_version == LATEST_SCHEMA_VERSION:
        assert_schema_current(connection)
    elif (
        current_version != 0
        and not SUPPORTED_UPGRADE_VERSION <= current_version < LATEST_SCHEMA_VERSION
    ):
        current_label = migration_label_for_version(MIGRATIONS_DIR, current_version)
        raise RuntimeError(
            f"Unsupported database schema {current_label} (ledger {current_version}); "
            f"expected a fresh database or ledger {SUPPORTED_UPGRADE_VERSION} "
            f"through {LATEST_SCHEMA_VERSION - 1}."
        )

    if current_version >= 29:
        applied = (
            0 if current_version == LATEST_SCHEMA_VERSION
            else _run_schema_migrations(connection)
        )
        if standards_path is not None:
            from swimresults.results.standards.repository import copy_reference
            from swimresults.platform.transactions import transaction

            with transaction(connection):
                copy_reference(connection, standards_path)
        return applied

    _upgrade_import_reviews(connection)
    initialize_control_schema(connection)
    _validate_legacy_tables_empty(connection)
    _upgrade_tenant_course_season_rosters(connection)
    _upgrade_tenant_roster_member_ages(connection)
    applied = run_migrations(connection, MIGRATIONS_DIR, through_version=28)
    _materialize_tenant_rosters(connection)
    _upgrade_tenant_course_season_rosters(connection)
    _upgrade_tenant_roster_member_ages(connection)
    _backfill_tenant_hy3_roster_members(connection)
    _backfill_tenant_meet_event_eligibility(connection)
    _repair_official_fmc_2025_2026_long_roster(connection)
    from swimresults.platform.shared_schema import cutover

    restore_namespace_row = connection.execute(
        "SELECT namespace_slug FROM clubs ORDER BY club_id DESC LIMIT 1"
    ).fetchone()
    restore_namespace = (
        str(restore_namespace_row[0]) if restore_namespace_row else None
    )
    cutover(connection, standards_path or DEFAULT_STANDARDS_DB_PATH)
    applied += 1 + _run_schema_migrations(connection, restore_namespace=restore_namespace)
    if standards_path is not None:
        from swimresults.results.standards.repository import copy_reference
        from swimresults.platform.transactions import transaction

        with transaction(connection):
            copy_reference(connection, standards_path)
    return applied


def _materialize_tenant_rosters(connection: sqlite3.Connection) -> None:
    """Install the new tenant tables and system Archive for known clubs."""
    from swimresults.platform.legacy_namespace import provision_club_namespace

    rows = connection.execute(
        "SELECT namespace_slug FROM clubs ORDER BY club_id"
    ).fetchall()
    for row in rows:
        provision_club_namespace(
            connection,
            str(row[0]),
            include_results_tables=True,
            include_hy3_tables=True,
        )
        from swimresults.imports.repository import backfill_result_evidence

        if {"source_url", "round_name", "time_text", "event_id"}.issubset(
            _table_columns(connection, f"club_{row[0]}__results")
        ):
            backfill_result_evidence(connection)
            connection.commit()


def _quote_identifier(value: str) -> str:
    return '"' + value.replace('"', '""') + '"'


def _backfill_tenant_meet_event_eligibility(connection: sqlite3.Connection) -> None:
    from swimresults.imports.formats.hy3 import parse_hy3_file_full
    from swimresults.imports.formats.meet_manager import parse_meet_manager_file
    from swimresults.shared.time_utils import event_age_bounds

    marker_name = "imported-meet-event-eligibility-v1"
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS roster_data_migration_markers (
            marker_name TEXT PRIMARY KEY,
            applied_at TEXT NOT NULL,
            status TEXT NOT NULL
        )
        """
    )
    if (
        connection.execute(
            "SELECT 1 FROM roster_data_migration_markers WHERE marker_name = ?",
            (marker_name,),
        ).fetchone()
        is not None
    ):
        return

    for row in connection.execute(
        "SELECT namespace_slug FROM clubs ORDER BY club_id"
    ).fetchall():
        namespace = str(row[0])
        results_table = _quote_identifier(f"club_{namespace}__results")
        eligibility_table = _quote_identifier(
            f"club_{namespace}__imported_meet_event_eligibility"
        )
        sources = connection.execute(
            f"""
            SELECT DISTINCT source_url, meet_id
            FROM {results_table}
            WHERE lower(source_url) LIKE '%.hy3' OR lower(source_url) LIKE '%.mdb'
            """
        ).fetchall()
        for source_file, meet_id in sources:
            path = Path(str(source_file))
            if not path.is_file():
                continue
            try:
                if path.suffix.lower() == ".mdb":
                    _swimmers, _meet, parsed_results = parse_meet_manager_file(path)
                else:
                    _swimmers, _meet, parsed_results = parse_hy3_file_full(path)
            except (OSError, ValueError):
                continue
            values = {
                (str(result.gender), minimum, maximum)
                for result in parsed_results
                if result.gender in {"M", "F"}
                and result.event_age is not None
                and (bounds := event_age_bounds(result.event_age)) is not None
                for minimum, maximum in (bounds,)
            }
            connection.executemany(
                f"""
                INSERT OR IGNORE INTO {eligibility_table} (
                    source_file, meet_id, gender, low_age, high_age
                ) VALUES (?, ?, ?, ?, ?)
                """,
                [
                    (str(source_file), int(meet_id), gender, minimum, maximum)
                    for gender, minimum, maximum in values
                ],
            )

    connection.execute(
        """
        INSERT INTO roster_data_migration_markers (marker_name, applied_at, status)
        VALUES (?, ?, 'applied')
        """,
        (marker_name, datetime.now(UTC).isoformat()),
    )
    connection.commit()


def _repair_official_fmc_2025_2026_long_roster(connection: sqlite3.Connection) -> None:
    from swimresults.athletes.rosters.file import parse_roster_file

    marker_name = "official-fmc-2025-2026-long-roster-v4"
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS roster_data_migration_markers (
            marker_name TEXT PRIMARY KEY,
            applied_at TEXT NOT NULL,
            status TEXT NOT NULL
        )
        """
    )
    if (
        connection.execute(
            "SELECT 1 FROM roster_data_migration_markers WHERE marker_name = ?",
            (marker_name,),
        ).fetchone()
        is not None
    ):
        return

    def mark_skipped() -> None:
        connection.execute(
            """
            INSERT OR IGNORE INTO roster_data_migration_markers (marker_name, applied_at, status)
            VALUES (?, ?, 'not-applicable')
            """,
            (marker_name, datetime.now(UTC).isoformat()),
        )
        connection.commit()

    roster_path = RESOURCES_DIR / "FMC_LCM_2026_Roster.xlsx"
    if not roster_path.is_file():
        return
    tables = {
        str(row[0])
        for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
        ).fetchall()
    }
    rosters_table = "club_fmc__team_rosters"
    members_table = "club_fmc__team_roster_members"
    swimmers_table = "club_fmc__swimmers"
    if not {rosters_table, members_table, swimmers_table}.issubset(tables):
        mark_skipped()
        return
    if "usaswimming_id" not in _table_columns(connection, swimmers_table):
        mark_skipped()
        return

    eligibility_date = date(2026, 7, 31)
    workbook_members = [
        member
        for member in parse_roster_file(roster_path, swimmers_only=True)
        if member.birthday and member.id_card_number.strip()
    ]
    official_members = []
    for member in workbook_members:
        eligibility_age = age_on_date(member.birthday, eligibility_date)
        if eligibility_age is not None and eligibility_age >= 0:
            official_members.append(member)
    if len(official_members) != 284:
        raise RuntimeError(
            "The official FMC 2025-2026 Long Course roster is not the expected 284 swimmers."
        )
    official_by_id = {
        "".join(member.id_card_number.split()).upper(): member
        for member in official_members
    }
    workbook_ids = {
        "".join(member.id_card_number.split()).upper() for member in workbook_members
    }
    if len(official_by_id) != len(official_members):
        raise RuntimeError(
            "The official FMC 2025-2026 Long Course roster contains duplicate IDs."
        )

    placeholders = ", ".join("?" for _ in official_by_id)
    swimmer_rows = connection.execute(
        f"""
        SELECT swimmer_id, UPPER(REPLACE(COALESCE(usaswimming_id, ''), ' ', '')) AS usaswimming_id
        FROM {_quote_identifier(swimmers_table)}
        WHERE UPPER(REPLACE(COALESCE(usaswimming_id, ''), ' ', '')) IN ({placeholders})
        """,
        tuple(official_by_id),
    ).fetchall()
    swimmer_by_id: dict[str, int] = {}
    for row in swimmer_rows:
        usaswimming_id = str(row[1])
        if usaswimming_id in swimmer_by_id:
            raise RuntimeError(
                f"FMC has duplicate swimmer identities for USA Swimming ID {usaswimming_id}."
            )
        swimmer_by_id[usaswimming_id] = int(row[0])
    if not swimmer_by_id:
        mark_skipped()
        return
    if set(swimmer_by_id) != set(official_by_id):
        missing_count = len(set(official_by_id) - set(swimmer_by_id))
        raise RuntimeError(
            f"FMC's official 2025-2026 Long Course roster is missing {missing_count} swimmer identities."
        )

    quoted_rosters = _quote_identifier(rosters_table)
    quoted_members = _quote_identifier(members_table)
    timestamp = "2026-08-11T00:00:00+00:00"
    connection.execute("BEGIN IMMEDIATE")
    try:
        connection.execute(
            f"""
            INSERT OR IGNORE INTO {quoted_rosters} (
                name, roster_kind, season_id, course_type, owner_only,
                created_at, created_by, updated_at, updated_by
            ) VALUES ('2025-2026 Long Course', 'seasonal', 29, 'long', 0,
                      ?, 'migration-025-restore-over-18', ?, 'migration-025-restore-over-18')
            """,
            (timestamp, timestamp),
        )
        roster_row = connection.execute(
            f"""
            SELECT team_roster_id
            FROM {quoted_rosters}
            WHERE roster_kind = 'seasonal' AND season_id = 29 AND course_type = 'long'
            """
        ).fetchone()
        if roster_row is None:
            raise RuntimeError(
                "The official FMC Long Course roster could not be created."
            )
        roster_id = int(roster_row[0])
        official_swimmer_ids = {swimmer_by_id[value] for value in official_by_id}
        legacy_eligible_swimmer_ids = {
            swimmer_by_id[usaswimming_id]
            for usaswimming_id, member in official_by_id.items()
            if age_on_date(member.birthday, eligibility_date) <= 18
        }
        for usaswimming_id, member in official_by_id.items():
            swimmer_id = swimmer_by_id[usaswimming_id]
            connection.execute(
                f"""
                INSERT OR IGNORE INTO {quoted_members} (
                    team_roster_id, swimmer_id, eligibility_age,
                    added_at, added_by, updated_at, updated_by
                ) VALUES (?, ?, ?, ?, 'migration-025-restore-over-18',
                          ?, 'migration-025-restore-over-18')
                """,
                (
                    roster_id,
                    swimmer_id,
                    age_on_date(member.birthday, eligibility_date),
                    timestamp,
                    timestamp,
                ),
            )
            connection.execute(
                f"""
                UPDATE {quoted_members}
                SET eligibility_age = ?
                WHERE team_roster_id = ? AND swimmer_id = ?
                """,
                (age_on_date(member.birthday, eligibility_date), roster_id, swimmer_id),
            )

        current_row = connection.execute(
            f"""
            SELECT team_roster_id
            FROM {quoted_rosters}
            WHERE roster_kind = 'seasonal' AND season_id = 30 AND course_type = 'short'
            """
        ).fetchone()
        if current_row is not None:
            current_roster_id = int(current_row[0])
            current_ids = {
                int(row[0])
                for row in connection.execute(
                    f"SELECT swimmer_id FROM {quoted_members} WHERE team_roster_id = ?",
                    (current_roster_id,),
                ).fetchall()
            }
            current_identity_ids = {
                str(row[0])
                for row in connection.execute(
                    f"""
                    SELECT UPPER(REPLACE(COALESCE(s.usaswimming_id, ''), ' ', ''))
                    FROM {_quote_identifier(swimmers_table)} s
                    JOIN {quoted_members} member ON member.swimmer_id = s.swimmer_id
                    WHERE member.team_roster_id = ?
                    """,
                    (current_roster_id,),
                ).fetchall()
                if str(row[0])
            }
            legacy_copy_audit = False
            if "audit_logs" in tables:
                for row in connection.execute(
                    """
                    SELECT metadata_json
                    FROM audit_logs
                    WHERE action = 'season.roster_saved' AND club_slug = 'fmc'
                    ORDER BY audit_log_id DESC
                    """
                ).fetchall():
                    try:
                        metadata = json.loads(str(row[0] or "{}"))
                    except json.JSONDecodeError:
                        continue
                    if (
                        int(metadata.get("season_id") or -1) == 30
                        and int(metadata.get("active_count") or -1) >= len(current_ids)
                        and int(metadata.get("archived", -1)) == 0
                    ):
                        legacy_copy_audit = True
                        break
            if (
                legacy_copy_audit
                and current_ids == legacy_eligible_swimmer_ids
                and current_identity_ids <= workbook_ids
            ):
                for usaswimming_id, member in official_by_id.items():
                    swimmer_id = swimmer_by_id[usaswimming_id]
                    connection.execute(
                        f"""
                        INSERT OR IGNORE INTO {quoted_members} (
                            team_roster_id, swimmer_id, eligibility_age,
                            added_at, added_by, updated_at, updated_by
                        ) VALUES (?, ?, ?, ?, 'migration-025-restore-over-18',
                                  ?, 'migration-025-restore-over-18')
                        """,
                        (
                            current_roster_id,
                            swimmer_id,
                            age_on_date(member.birthday, eligibility_date),
                            timestamp,
                            timestamp,
                        ),
                    )
                    connection.execute(
                        f"""
                        UPDATE {quoted_members}
                        SET eligibility_age = ?
                        WHERE team_roster_id = ? AND swimmer_id = ?
                        """,
                        (
                            age_on_date(member.birthday, eligibility_date),
                            current_roster_id,
                            swimmer_id,
                        ),
                    )
        connection.execute(
            """
            INSERT INTO roster_data_migration_markers (marker_name, applied_at, status)
            VALUES (?, ?, 'applied')
            """,
            (marker_name, timestamp),
        )
        connection.commit()
    except Exception:
        connection.rollback()
        raise


def _table_columns(connection: sqlite3.Connection, table_name: str) -> set[str]:
    return {
        str(row[1])
        for row in connection.execute(
            f"PRAGMA table_info({_quote_identifier(table_name)})"
        ).fetchall()
    }


def _upgrade_tenant_roster_member_ages(connection: sqlite3.Connection) -> None:
    member_tables = [
        str(row[0])
        for row in connection.execute(
            """
            SELECT name
            FROM sqlite_master
            WHERE type = 'table' AND name LIKE 'club_%__team_roster_members'
            ORDER BY name
            """
        ).fetchall()
    ]
    for members_table in member_tables:
        prefix = members_table.removesuffix("team_roster_members")
        rosters_table = f"{prefix}team_rosters"
        results_table = f"{prefix}results"
        swimmers_table = f"{prefix}swimmers"
        existing_tables = {
            str(row[0])
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
        if (
            rosters_table not in existing_tables
            or swimmers_table not in existing_tables
        ):
            continue
        quoted_members = _quote_identifier(members_table)
        quoted_rosters = _quote_identifier(rosters_table)
        quoted_swimmers = _quote_identifier(swimmers_table)
        connection.execute("BEGIN IMMEDIATE")
        try:
            if "eligibility_age" not in _table_columns(connection, members_table):
                connection.execute(
                    f"ALTER TABLE {quoted_members} ADD COLUMN eligibility_age INTEGER"
                )
            result_columns = (
                _table_columns(connection, results_table)
                if results_table in existing_tables
                else set()
            )
            if {"swimmer_id", "season_id", "event_course", "swimmer_age"}.issubset(
                result_columns
            ):
                quoted_results = _quote_identifier(results_table)
                connection.execute(
                    f"""
                    UPDATE {quoted_members} AS member
                    SET eligibility_age = (
                        SELECT MAX(result.swimmer_age)
                        FROM {quoted_rosters} AS roster
                        JOIN {quoted_results} AS result
                          ON result.swimmer_id = member.swimmer_id
                         AND result.season_id = roster.season_id
                         AND CASE WHEN result.event_course = 'L' THEN 'long' ELSE 'short' END = roster.course_type
                        WHERE roster.team_roster_id = member.team_roster_id
                          AND roster.roster_kind = 'seasonal'
                          AND result.swimmer_age >= 0
                    )
                    WHERE member.eligibility_age IS NULL
                    """
                )
            if "swimmer_age" in _table_columns(connection, swimmers_table):
                connection.execute(
                    f"""
                    UPDATE {quoted_members} AS member
                    SET eligibility_age = (
                        SELECT swimmer.swimmer_age
                        FROM {quoted_swimmers} AS swimmer
                        WHERE swimmer.swimmer_id = member.swimmer_id
                          AND swimmer.swimmer_age >= 0
                    )
                    WHERE member.eligibility_age IS NULL
                      AND EXISTS (
                          SELECT 1
                          FROM {quoted_rosters} AS roster
                          WHERE roster.team_roster_id = member.team_roster_id
                            AND roster.roster_kind = 'seasonal'
                            AND roster.created_by NOT LIKE 'migration-%'
                      )
                    """
                )
            roster_columns = _table_columns(connection, rosters_table)
            swimmer_columns = _table_columns(connection, swimmers_table)
            profile_table = f"{prefix}swimmer_identity_profiles"
            profile_columns = (
                _table_columns(connection, profile_table)
                if profile_table in existing_tables
                else set()
            )
            can_find_meet_dates = (
                results_table in existing_tables
                and f"{prefix}swimmer_meets" in existing_tables
                and {"swimmer_id", "meet_id", "season_id", "event_course"}.issubset(
                    _table_columns(connection, results_table)
                )
                and {"swimmer_id", "meet_id", "meet_date"}.issubset(
                    _table_columns(connection, f"{prefix}swimmer_meets")
                )
            )
            if {"season_id", "course_type", "roster_kind"}.issubset(
                roster_columns
            ) and {
                "swimmer_id",
                "swimmer_age",
            }.issubset(swimmer_columns):
                quoted_profile = _quote_identifier(profile_table)
                birth_date_select = (
                    "profile.birth_date" if "birth_date" in profile_columns else "NULL"
                )
                profile_join = (
                    f"LEFT JOIN {quoted_profile} AS profile ON profile.swimmer_id = member.swimmer_id"
                    if "birth_date" in profile_columns
                    else ""
                )
                rows = connection.execute(
                    f"""
                    SELECT member.team_roster_id, member.swimmer_id,
                           roster.season_id, roster.course_type,
                           swimmer.swimmer_age, {birth_date_select}
                    FROM {quoted_members} AS member
                    JOIN {quoted_rosters} AS roster
                      ON roster.team_roster_id = member.team_roster_id
                    JOIN {quoted_swimmers} AS swimmer
                      ON swimmer.swimmer_id = member.swimmer_id
                    {profile_join}
                    WHERE roster.roster_kind = 'seasonal'
                      AND member.eligibility_age IS NULL
                    """
                ).fetchall()
                for row in rows:
                    roster_id = int(row[0])
                    swimmer_id = int(row[1])
                    season_id = int(row[2])
                    selected_course_type = str(row[3])
                    reference_date: date | None = None
                    if can_find_meet_dates:
                        meet_row = connection.execute(
                            f"""
                            SELECT MIN(meet.meet_date)
                            FROM {_quote_identifier(results_table)} AS result
                            JOIN {_quote_identifier(f"{prefix}swimmer_meets")} AS meet
                              ON meet.swimmer_id = result.swimmer_id
                             AND meet.meet_id = result.meet_id
                            WHERE result.swimmer_id = ?
                              AND result.season_id = ?
                              AND CASE WHEN result.event_course = 'L' THEN 'long' ELSE 'short' END = ?
                              AND meet.meet_date IS NOT NULL
                            """,
                            (swimmer_id, season_id, selected_course_type),
                        ).fetchone()
                        if meet_row is not None and meet_row[0]:
                            try:
                                reference_date = date.fromisoformat(str(meet_row[0]))
                            except ValueError:
                                reference_date = None
                    if reference_date is None:
                        start_year = SEASON_EPOCH_YEAR + season_id
                        reference_date = date(
                            start_year + 1,
                            1 if selected_course_type == "short" else 6,
                            1,
                        )
                    eligibility_age = age_on_date(row[5], reference_date)
                    if eligibility_age is None and row[4] is not None:
                        eligibility_age = int(row[4])
                    if eligibility_age is None or eligibility_age < 0:
                        continue
                    connection.execute(
                        f"""
                        UPDATE {quoted_members}
                        SET eligibility_age = ?
                        WHERE team_roster_id = ? AND swimmer_id = ?
                        """,
                        (eligibility_age, roster_id, swimmer_id),
                    )
            connection.commit()
        except Exception:
            connection.rollback()
            raise


def _backfill_tenant_hy3_roster_members(connection: sqlite3.Connection) -> None:
    roster_tables = [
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
    existing_tables = {
        str(row[0])
        for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
        ).fetchall()
    }
    timestamp = datetime.now(UTC).isoformat()
    for rosters_table in roster_tables:
        prefix = rosters_table.removesuffix("team_rosters")
        members_table = f"{prefix}team_roster_members"
        results_table = f"{prefix}results"
        records_table = f"{prefix}hy3_swimmer_records"
        swimmers_table = f"{prefix}swimmers"
        meets_table = f"{prefix}swimmer_meets"
        required_tables = {
            members_table,
            results_table,
            records_table,
            swimmers_table,
        }
        if not required_tables.issubset(existing_tables):
            continue
        if not {"source_url", "season_id", "event_course"}.issubset(
            _table_columns(connection, results_table)
        ):
            continue
        if not {"source_file", "fmc_swimmer_id", "age", "dob"}.issubset(
            _table_columns(connection, records_table)
        ):
            continue

        quoted_rosters = _quote_identifier(rosters_table)
        quoted_members = _quote_identifier(members_table)
        quoted_results = _quote_identifier(results_table)
        quoted_records = _quote_identifier(records_table)
        quoted_swimmers = _quote_identifier(swimmers_table)
        source_pairs: dict[str, set[tuple[int, str]]] = {}
        for row in connection.execute(
            f"""
            SELECT source_url, season_id,
                   CASE WHEN event_course = 'L' THEN 'long' ELSE 'short' END AS course_type
            FROM {quoted_results}
            WHERE season_id IS NOT NULL
              AND event_course IN ('Y', 'S', 'L')
              AND LENGTH(source_url) > 0
            GROUP BY source_url, season_id, course_type
            """
        ).fetchall():
            source_pairs.setdefault(str(row[0]), set()).add((int(row[1]), str(row[2])))

        connection.execute("BEGIN IMMEDIATE")
        try:
            for source_file, pairs in source_pairs.items():
                if len(pairs) != 1:
                    continue
                season_id, selected_course_type = next(iter(pairs))
                meet_date: date | None = None
                if meets_table in existing_tables and {
                    "source_url",
                    "meet_date",
                }.issubset(_table_columns(connection, meets_table)):
                    row = connection.execute(
                        f"SELECT MIN(meet_date) FROM {_quote_identifier(meets_table)} WHERE source_url = ?",
                        (source_file,),
                    ).fetchone()
                    if row is not None and row[0]:
                        try:
                            meet_date = date.fromisoformat(str(row[0]))
                        except ValueError:
                            meet_date = None

                evidence_ages: dict[int, int] = {}
                rows = connection.execute(
                    f"""
                    SELECT record.fmc_swimmer_id, record.age, record.dob
                    FROM {quoted_records} AS record
                    JOIN {quoted_swimmers} AS swimmer
                      ON swimmer.swimmer_id = record.fmc_swimmer_id
                    WHERE record.source_file = ?
                      AND record.fmc_swimmer_id IS NOT NULL
                    """,
                    (source_file,),
                ).fetchall()
                for row in rows:
                    swimmer_id = int(row[0])
                    evidence_age = (
                        int(row[1])
                        if row[1] is not None
                        else age_on_date(row[2], meet_date)
                    )
                    if evidence_age is None or evidence_age < 0:
                        continue
                    evidence_ages.setdefault(swimmer_id, evidence_age)
                if not evidence_ages:
                    continue

                roster = connection.execute(
                    f"""
                    SELECT team_roster_id
                    FROM {quoted_rosters}
                    WHERE roster_kind = 'seasonal' AND season_id = ? AND course_type = ?
                    """,
                    (season_id, selected_course_type),
                ).fetchone()
                if roster is None:
                    connection.execute(
                        f"""
                        INSERT INTO {quoted_rosters} (
                            name, roster_kind, season_id, course_type, owner_only,
                            created_at, created_by, updated_at, updated_by
                        ) VALUES (?, 'seasonal', ?, ?, 0, ?, 'migration-021-hy3', ?, 'migration-021-hy3')
                        """,
                        (
                            roster_season_label(season_id, selected_course_type),
                            season_id,
                            selected_course_type,
                            timestamp,
                            timestamp,
                        ),
                    )
                    roster = connection.execute(
                        f"""
                        SELECT team_roster_id
                        FROM {quoted_rosters}
                        WHERE roster_kind = 'seasonal' AND season_id = ? AND course_type = ?
                        """,
                        (season_id, selected_course_type),
                    ).fetchone()
                roster_id = int(roster[0])
                for swimmer_id, evidence_age in evidence_ages.items():
                    connection.execute(
                        f"""
                        INSERT OR IGNORE INTO {quoted_members} (
                            team_roster_id, swimmer_id, eligibility_age,
                            added_at, added_by, updated_at, updated_by
                        ) VALUES (?, ?, ?, ?, 'migration-021-hy3', ?, 'migration-021-hy3')
                        """,
                        (roster_id, swimmer_id, evidence_age, timestamp, timestamp),
                    )
                    connection.execute(
                        f"""
                        UPDATE {quoted_members}
                        SET eligibility_age = COALESCE(eligibility_age, ?)
                        WHERE team_roster_id = ? AND swimmer_id = ?
                        """,
                        (evidence_age, roster_id, swimmer_id),
                    )
            connection.commit()
        except Exception:
            connection.rollback()
            raise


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
                connection.execute(
                    f"ALTER TABLE {quoted_rosters} RENAME TO {quoted_old}"
                )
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
                    roster_course_type = (
                        course_type(row["default_course"])
                        if roster_kind == "seasonal"
                        else None
                    )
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
                            int(row["team_roster_id"]),
                            name,
                            roster_kind,
                            season_id,
                            roster_course_type,
                            int(row["owner_only"]),
                            row["created_at"],
                            row["created_by"],
                            row["updated_at"],
                            row["updated_by"],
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
                if (
                    planned_meets_table in existing_tables
                    and entries_table in existing_tables
                ):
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
                if (
                    members_table in existing_tables
                    and swimmers_table in existing_tables
                ):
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


def _upgrade_import_reviews(connection: sqlite3.Connection) -> None:
    names = [
        str(row[0])
        for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name LIKE 'club_%__import_runs'"
        )
    ]
    for name in names:
        columns = _table_columns(connection, name)
        for column in ("review_json", "timings_json"):
            if column not in columns:
                connection.execute(
                    f"ALTER TABLE {_quote_identifier(name)} ADD COLUMN {column} TEXT NOT NULL DEFAULT '{{}}'"
                )
    connection.commit()
