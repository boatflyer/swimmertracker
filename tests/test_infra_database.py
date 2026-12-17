import sqlite3
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from swimresults.platform.legacy_namespace import provision_club_namespace as provision_legacy
from tests._test_data import init_db
from swimresults.platform.database import connect_results_db, configure_sqlite_runtime
from swimresults.platform.migrations import (
    get_schema_version,
    latest_migration_label,
    latest_migration_version,
    migration_files,
    migration_label_for_version,
    set_schema_version,
)
from swimresults.platform.schema import (
    LATEST_SCHEMA_LABEL,
    LATEST_SCHEMA_VERSION,
    TENANT_TABLES,
    assert_schema_current,
    _backfill_tenant_meet_event_eligibility,
    initialize_control_schema,
    migrate_database,
)


class InfraDatabaseTests(unittest.TestCase):
    def test_runtime_uses_memory_temps_and_normal_sync_only_for_wal(self) -> None:
        with TemporaryDirectory() as temporary:
            with sqlite3.connect(Path(temporary) / "runtime.sqlite") as connection:
                configure_sqlite_runtime(connection)
                self.assertEqual(connection.execute("PRAGMA journal_mode").fetchone()[0], "wal")
                self.assertEqual(connection.execute("PRAGMA synchronous").fetchone()[0], 1)
                self.assertEqual(connection.execute("PRAGMA temp_store").fetchone()[0], 2)
                self.assertEqual(connection.execute("PRAGMA foreign_keys").fetchone()[0], 1)
                connection.execute("CREATE TEMP TABLE work (value INTEGER)")
                connection.execute("INSERT INTO work VALUES (1)")
                self.assertEqual(connection.execute("SELECT value FROM work").fetchone()[0], 1)
        with sqlite3.connect(":memory:") as connection:
            connection.execute("PRAGMA synchronous=FULL")
            configure_sqlite_runtime(connection)
            self.assertEqual(connection.execute("PRAGMA journal_mode").fetchone()[0], "memory")
            self.assertEqual(connection.execute("PRAGMA synchronous").fetchone()[0], 2)
            self.assertEqual(connection.execute("PRAGMA temp_store").fetchone()[0], 2)

    def test_fresh_database_installs_current_control_schema(self) -> None:
        connection = sqlite3.connect(":memory:")
        configure_sqlite_runtime(connection)

        self.assertEqual(migrate_database(connection), LATEST_SCHEMA_VERSION - 16)
        self.assertEqual(get_schema_version(connection), LATEST_SCHEMA_VERSION)
        tables = {
            row[0]
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
        self.assertTrue({"clubs", "coach_accounts", "audit_logs"}.issubset(tables))
        self.assertFalse(set(TENANT_TABLES).intersection(tables))
        self.assertEqual(migrate_database(connection), 0)

    def test_current_club_schema_has_full_catalog_entries_and_nullable_share_expiry(self) -> None:
        connection = sqlite3.connect(":memory:")
        connection.row_factory = sqlite3.Row
        init_db(connection)
        self.assertIsNone(
            connection.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'meet_events'"
            ).fetchone()
        )
        expires_column = next(
            row for row in connection.execute("PRAGMA main.table_info(family_links)")
            if row["name"] == "expires_at"
        )
        self.assertEqual(expires_column["notnull"], 0)
        connection.close()

    def test_current_schema_rejects_a_missing_migration_ledger_row(self) -> None:
        connection = sqlite3.connect(":memory:")
        init_db(connection)
        connection.execute("DELETE FROM schema_version WHERE version = 33")
        connection.commit()
        with self.assertRaisesRegex(RuntimeError, "ledger is incomplete"):
            assert_schema_current(connection)
        with self.assertRaisesRegex(RuntimeError, "ledger is incomplete"):
            migrate_database(connection)
        connection.close()

    def test_result_source_must_match_fact_athlete_and_meet(self) -> None:
        from tests.test_webapp import WebAppTests

        fixture = WebAppTests(methodName="runTest")
        fixture.setUp()
        try:
            connection = sqlite3.connect(fixture.db_path)
            configure_sqlite_runtime(connection)
            source = connection.execute(
                "SELECT club_id, swimmer_id, meet_id, result_id, source_url "
                "FROM result_sources WHERE meet_id IS NOT NULL LIMIT 1"
            ).fetchone()
            self.assertIsNotNone(source)
            club_id, swimmer_id, meet_id, result_id, source_url = source
            other = connection.execute(
                "SELECT swimmer_id, athlete_id FROM club_athletes "
                "WHERE club_id=? AND athlete_id != "
                "(SELECT athlete_id FROM result_facts WHERE result_id=?) LIMIT 1",
                (club_id, result_id),
            ).fetchone()
            self.assertIsNotNone(other)
            with self.assertRaisesRegex(sqlite3.IntegrityError, "does not match fact"):
                connection.execute(
                    "INSERT INTO result_sources "
                    "(club_id, swimmer_id, meet_id, result_id, source_url, source_key) "
                    "VALUES (?,?,?,?,?,?)",
                    (club_id, other[0], meet_id, result_id, source_url, "audit-mismatched-athlete"),
                )
            with self.assertRaisesRegex(sqlite3.IntegrityError, "immutable"):
                connection.execute(
                    "UPDATE result_facts SET athlete_id=? WHERE result_id=?",
                    (other[1], result_id),
                )
            connection.rollback()
            connection.close()
        finally:
            fixture.tearDown()

    def test_manual_pb_migration_backfills_unlinked_results_and_drops_parallel_table(self) -> None:
        connection = sqlite3.connect(":memory:")
        connection.row_factory = sqlite3.Row
        configure_sqlite_runtime(connection)
        initialize_control_schema(connection)
        connection.executescript(
            """
            ALTER TABLE clubs ADD COLUMN retired_at TEXT;
            INSERT INTO clubs (
                club_id, slug, namespace_slug, display_name, created_at,
                updated_at, created_by, retired_at
            ) VALUES (1, 'fmc', 'fmc', 'FMC', 'now', 'now', 'test', NULL);
            CREATE TABLE athletes (
                athlete_id INTEGER PRIMARY KEY,
                identity_key TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL,
                gender TEXT NOT NULL,
                birth_date TEXT
            );
            CREATE TABLE canonical_meets (
                canonical_meet_id INTEGER PRIMARY KEY,
                identity_key TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL,
                start_date TEXT,
                end_date TEXT,
                venue TEXT,
                course TEXT
            );
            CREATE TABLE club_athletes (
                club_id INTEGER NOT NULL REFERENCES clubs,
                swimmer_id INTEGER NOT NULL,
                athlete_id INTEGER NOT NULL REFERENCES athletes,
                PRIMARY KEY (club_id, swimmer_id)
            );
            CREATE TABLE meet_keys (
                club_id INTEGER NOT NULL REFERENCES clubs,
                meet_id INTEGER NOT NULL,
                canonical_meet_id INTEGER NOT NULL REFERENCES canonical_meets,
                PRIMARY KEY (club_id, meet_id)
            );
            CREATE TABLE athlete_transfers (
                transfer_id INTEGER PRIMARY KEY,
                athlete_id INTEGER NOT NULL REFERENCES athletes,
                source_club_id INTEGER NOT NULL REFERENCES clubs,
                destination_club_id INTEGER NOT NULL REFERENCES clubs,
                effective_date TEXT NOT NULL,
                history_policy TEXT NOT NULL,
                actor TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE result_facts (
                result_id INTEGER PRIMARY KEY,
                athlete_id INTEGER NOT NULL REFERENCES athletes,
                canonical_meet_id INTEGER NOT NULL REFERENCES canonical_meets,
                fact_key TEXT NOT NULL UNIQUE,
                season_id INTEGER,
                swimmer_age INTEGER,
                event_age TEXT,
                event_id TEXT NOT NULL,
                event_name TEXT NOT NULL,
                event_course TEXT,
                event_distance INTEGER,
                event_stroke TEXT,
                num_legs INTEGER,
                round_name TEXT,
                time_text TEXT NOT NULL,
                time_seconds REAL,
                place_text TEXT,
                improvement_text TEXT,
                flags TEXT
            );
            CREATE TABLE result_sources (
                club_id INTEGER NOT NULL REFERENCES clubs,
                swimmer_id INTEGER NOT NULL,
                meet_id INTEGER NOT NULL,
                result_id INTEGER NOT NULL REFERENCES result_facts,
                source_url TEXT NOT NULL,
                result_url TEXT,
                source_key TEXT NOT NULL,
                PRIMARY KEY (club_id, source_key),
                FOREIGN KEY (club_id, swimmer_id)
                    REFERENCES club_athletes(club_id, swimmer_id),
                FOREIGN KEY (club_id, meet_id)
                    REFERENCES meet_keys(club_id, meet_id)
            );
            CREATE TABLE result_grants (
                club_id INTEGER NOT NULL REFERENCES clubs,
                result_id INTEGER NOT NULL REFERENCES result_facts,
                transfer_id INTEGER NOT NULL REFERENCES athlete_transfers,
                PRIMARY KEY (club_id, result_id)
            );
            CREATE TABLE manual_pb_baselines (
                club_id INTEGER NOT NULL REFERENCES clubs,
                swimmer_id INTEGER NOT NULL,
                season_id INTEGER NOT NULL,
                event_course TEXT NOT NULL,
                event_distance INTEGER NOT NULL,
                event_stroke TEXT NOT NULL,
                time_text TEXT NOT NULL,
                time_seconds REAL NOT NULL,
                created_at TEXT NOT NULL,
                created_by TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                updated_by TEXT NOT NULL,
                PRIMARY KEY (
                    club_id, swimmer_id, season_id, event_course,
                    event_distance, event_stroke
                )
            );
            INSERT INTO athletes VALUES (1, 'athlete:1', 'Migration Swimmer', 'F', NULL);
            INSERT INTO canonical_meets VALUES (1, 'meet:1', 'Official Meet', '2026-01-01', NULL, NULL, 'Y');
            INSERT INTO club_athletes VALUES (1, 7, 1);
            INSERT INTO meet_keys VALUES (1, 9, 1);
            INSERT INTO result_facts VALUES (
                1, 1, 1, 'official-fact', 29, 15, '15-16', 'official-event',
                '50 Y Free', 'Y', 50, '1', 1, 'FIN', '24.00', 24.0,
                '1', NULL, NULL
            );
            INSERT INTO result_sources VALUES (
                1, 7, 9, 1, 'official.hy3', 'result://1', 'official-source'
            );
            INSERT INTO manual_pb_baselines VALUES (
                1, 7, 28, 'Y', 50, '1', '25.50', 25.5,
                '2025-08-01T00:00:00+00:00', 'first@example.com',
                '2026-08-01T00:00:00+00:00', 'editor@example.com'
            );
            """
        )
        from swimresults.platform.shared_schema import SPECS, _table_sql
        from swimresults.results.standards.repository import create_schema

        for name in ("planned_meets", "planned_meet_result_links", "swimmer_meets", "swimmer_identity_profiles", "team_rosters", "team_roster_members"):
            connection.execute(_table_sql(next(spec for spec in SPECS if spec.base_name == name)))
        create_schema(connection, include_applicability=False)
        connection.execute("ALTER TABLE club_athletes ADD COLUMN swimmer_age INTEGER")
        connection.execute("ALTER TABLE club_athletes ADD COLUMN swimmer_url TEXT NOT NULL DEFAULT 'import://migration-fixture'")
        set_schema_version(connection, 32)

        self.assertEqual(migrate_database(connection), LATEST_SCHEMA_VERSION - 32)

        self.assertIsNone(
            connection.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='manual_pb_baselines'"
            ).fetchone()
        )
        manual = connection.execute(
            """
            SELECT source.club_id, source.swimmer_id, source.meet_id,
                   source.source_url, source.result_url, source.created_at,
                   source.created_by, source.updated_at, source.updated_by,
                   fact.canonical_meet_id, fact.season_id, fact.event_course,
                   fact.event_distance, fact.event_stroke, fact.time_text,
                   fact.time_seconds, fact.flags, fact.origin
            FROM result_sources source
            JOIN result_facts fact USING (result_id)
            WHERE fact.origin = 'manual'
            """
        ).fetchone()
        self.assertEqual(
            dict(manual),
            {
                "club_id": 1,
                "swimmer_id": 7,
                "meet_id": None,
                "source_url": None,
                "result_url": None,
                "created_at": "2025-08-01T00:00:00+00:00",
                "created_by": "first@example.com",
                "updated_at": "2026-08-01T00:00:00+00:00",
                "updated_by": "editor@example.com",
                "canonical_meet_id": None,
                "season_id": 28,
                "event_course": "Y",
                "event_distance": 50,
                "event_stroke": "1",
                "time_text": "25.50",
                "time_seconds": 25.5,
                "flags": None,
                "origin": "manual",
            },
        )
        self.assertEqual(
            connection.execute(
                "SELECT COUNT(*) FROM result_facts WHERE origin='official'"
            ).fetchone()[0],
            1,
        )
        manual_result_id = connection.execute(
            "SELECT result_id FROM result_facts WHERE origin='manual'"
        ).fetchone()[0]
        with self.assertRaisesRegex(
            sqlite3.IntegrityError, "exactly one club owner"
        ):
            connection.execute(
                """
                INSERT INTO result_sources (
                    club_id, swimmer_id, meet_id, result_id, source_url,
                    result_url, source_key
                ) VALUES (1, 7, NULL, ?, NULL, NULL, 'second-owner')
                """,
                (manual_result_id,),
            )
        with self.assertRaisesRegex(
            sqlite3.IntegrityError, "cannot be transferred"
        ):
            connection.execute(
                "INSERT INTO result_grants VALUES (1, ?, 1)",
                (manual_result_id,),
            )
        self.assertEqual(connection.execute("PRAGMA foreign_key_check").fetchall(), [])
        connection.close()

    def test_version_17_migration_preserves_tenant_rows_and_drops_empty_bare_tables(self) -> None:
        with TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "version17.sqlite"
            connection = sqlite3.connect(db_path)
            initialize_control_schema(connection)
            connection.execute("INSERT INTO clubs(slug,namespace_slug,display_name,created_at,updated_at,created_by) VALUES ('fmc','fmc','FMC','now','now','test')")
            connection.commit()
            set_schema_version(connection, 17)
            provision_legacy(
                connection,
                "fmc",
                include_results_tables=True,
                include_hy3_tables=True,
            )
            connection.execute(
                """
                INSERT INTO swimmers (
                    swimmer_id, name, gender, hometown, swimmer_age, roster_page,
                    roster_url, swimmer_url, last_seen_at, last_synced_at, last_error
                ) VALUES (1, 'Migration Swimmer', 'F', NULL, 15, 0, '', '', '2026-08-09', NULL, NULL)
                """
            )
            connection.commit()
            connection.close()

            connection = sqlite3.connect(db_path)
            for table_name in TENANT_TABLES:
                connection.execute(f'CREATE TABLE IF NOT EXISTS "{table_name}" (placeholder INTEGER)')
            connection.commit()

            self.assertEqual(migrate_database(connection), LATEST_SCHEMA_VERSION - 17)
            self.assertEqual(get_schema_version(connection), LATEST_SCHEMA_VERSION)
            tables = {
                row[0]
                for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
            }
            self.assertFalse(set(TENANT_TABLES).intersection(tables))
            self.assertEqual(
                connection.execute("SELECT name FROM swimmers WHERE swimmer_id = 1").fetchone()[0],
                "Migration Swimmer",
            )
            connection.close()

    def test_version_19_migration_preserves_current_roster_and_backfills_course_seasons(self) -> None:
        connection = sqlite3.connect(":memory:")
        connection.row_factory = sqlite3.Row
        configure_sqlite_runtime(connection)
        initialize_control_schema(connection)
        set_schema_version(connection, 19)
        connection.executescript(
            """
            CREATE TABLE club_fmc__swimmers (
                swimmer_id INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                gender TEXT NOT NULL,
                swimmer_age INTEGER,
                last_error TEXT
            );
            CREATE TABLE club_fmc__results (
                swimmer_id INTEGER NOT NULL,
                meet_id INTEGER NOT NULL,
                season_id INTEGER,
                event_course TEXT
            );
            CREATE TABLE club_fmc__planned_meets (
                planned_meet_id INTEGER PRIMARY KEY,
                season_id INTEGER,
                course TEXT
            );
            CREATE TABLE club_fmc__planned_meet_entries (
                planned_meet_id INTEGER NOT NULL,
                swimmer_id INTEGER NOT NULL
            );
            CREATE TABLE club_fmc__team_rosters (
                team_roster_id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                roster_kind TEXT NOT NULL,
                season_id INTEGER,
                default_course TEXT,
                owner_only INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                created_by TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                updated_by TEXT NOT NULL
            );
            CREATE TABLE club_fmc__team_roster_members (
                team_roster_id INTEGER NOT NULL,
                swimmer_id INTEGER NOT NULL,
                added_at TEXT NOT NULL,
                added_by TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                updated_by TEXT NOT NULL,
                PRIMARY KEY (team_roster_id, swimmer_id)
            );
            INSERT INTO club_fmc__swimmers VALUES
                (1, 'Current Swimmer', 'F', 15, NULL),
                (2, 'Past Short Swimmer', 'F', 16, NULL),
                (3, 'Past Long Swimmer', 'M', 17, NULL);
            INSERT INTO club_fmc__team_rosters VALUES
                (1, 'Archive', 'archive', NULL, NULL, 1, 'now', 'system', 'now', 'system'),
                (2, '26-27', 'seasonal', 30, 'Y', 0, 'now', 'coach', 'now', 'coach');
            INSERT INTO club_fmc__team_roster_members VALUES
                (2, 1, 'now', 'coach', 'now', 'coach');
            INSERT INTO club_fmc__results VALUES
                (2, 10, 29, 'Y'),
                (3, 11, 29, 'L');
            """
        )
        connection.commit()

        from swimresults.platform.schema import _upgrade_tenant_course_season_rosters, _upgrade_tenant_roster_member_ages
        _upgrade_tenant_course_season_rosters(connection)
        _upgrade_tenant_roster_member_ages(connection)
        rosters = connection.execute(
            """
            SELECT team_roster_id, name, season_id, course_type
            FROM club_fmc__team_rosters
            WHERE roster_kind = 'seasonal'
            ORDER BY season_id, course_type
            """
        ).fetchall()
        self.assertEqual(
            [(row["name"], row["season_id"], row["course_type"]) for row in rosters],
            [
                ("2025-2026 Long Course", 29, "long"),
                ("2025-2026 Short Course", 29, "short"),
                ("2026-2027 Short Course", 30, "short"),
            ],
        )
        memberships = connection.execute(
            """
            SELECT roster.name, member.swimmer_id
            FROM club_fmc__team_roster_members member
            JOIN club_fmc__team_rosters roster USING(team_roster_id)
            WHERE roster.roster_kind = 'seasonal'
            ORDER BY roster.name, member.swimmer_id
            """
        ).fetchall()
        self.assertEqual(
            [(row["name"], row["swimmer_id"]) for row in memberships],
            [
                ("2025-2026 Long Course", 3),
                ("2025-2026 Short Course", 2),
                ("2026-2027 Short Course", 1),
            ],
        )
        current_age = connection.execute(
            """
            SELECT member.eligibility_age
            FROM club_fmc__team_roster_members member
            JOIN club_fmc__team_rosters roster USING(team_roster_id)
            WHERE roster.season_id = 30 AND roster.course_type = 'short'
            """
        ).fetchone()[0]
        self.assertEqual(current_age, 15)

    def test_version_20_migration_backfills_single_course_hy3_swimmers_without_results(self) -> None:
        connection = sqlite3.connect(":memory:")
        connection.row_factory = sqlite3.Row
        configure_sqlite_runtime(connection)
        initialize_control_schema(connection)
        connection.execute(
            """
            INSERT INTO clubs (
                slug, namespace_slug, display_name, team_codes, coach_email_domains,
                is_default, created_at, updated_at, created_by
            ) VALUES ('fmc', 'fmc', 'FMC', 'FMC', '', 1, 'now', 'now', 'test')
            """
        )
        connection.commit()
        set_schema_version(connection, 20)
        provision_legacy(
            connection,
            "fmc",
            include_results_tables=True,
            include_hy3_tables=True,
        )
        connection.executemany(
            """
            INSERT INTO swimmers (
                swimmer_id, name, gender, hometown, swimmer_age, roster_page,
                roster_url, swimmer_url, last_seen_at, last_synced_at, last_error,
                usaswimming_id
            ) VALUES (?, ?, 'F', NULL, ?, 0, '', '', '2026-03-18', NULL, NULL, ?)
            """,
            [
                (1, "Result Swimmer", 15, "RESULT12345678"),
                (2, "D1 Only Swimmer", 14, "D1ONLY12345678"),
                (3, "Unknown Age", None, "UNKNOWN1234567"),
            ],
        )
        source_file = "/uploads/single-course.hy3"
        connection.execute(
            """
            INSERT INTO swimmer_meets (
                swimmer_id, meet_id, meet_name, meet_date, meet_url, source_url
            ) VALUES (1, 10, 'Spring Invite', '2026-03-18', '', ?)
            """,
            (source_file,),
        )
        connection.execute(
            """
            INSERT INTO results (
                swimmer_id, meet_id, season_id, swimmer_age, event_age, event_id,
                event_name, event_course, event_distance, event_stroke, num_legs,
                round_name, time_text, time_seconds, place_text, improvement_text,
                flags, result_url, source_url
            ) VALUES (1, 10, 29, 15, '15-16', '1|100|Y|1', '100 Free', 'Y',
                      100, '1', 1, 'Finals', '52.00', 52.0, '1', NULL, NULL, '', ?)
            """,
            (source_file,),
        )
        connection.executemany(
            """
            INSERT INTO hy3_swimmer_records (
                source_file, line_number, member_key, usaswimming_id, fmc_swimmer_id,
                hy3_member_number, gender, last_name, first_name, preferred_name,
                middle_initial, age, dob, team_code, raw_record, imported_at
            ) VALUES (?, ?, ?, ?, ?, ?, 'F', ?, ?, '', '', ?, ?, 'FMC', 'D1', 'now')
            """,
            [
                (source_file, 1, "member-1", "RESULT12345678", 1, "00001", "Swimmer", "Result", 15, "2010-01-01"),
                (source_file, 2, "member-2", "D1ONLY12345678", 2, "00002", "Swimmer", "D1 Only", 14, "2011-01-01"),
                (source_file, 3, "member-3", "UNKNOWN1234567", 3, "00003", "Age", "Unknown", None, None),
            ],
        )
        connection.commit()

        self.assertEqual(migrate_database(connection), LATEST_SCHEMA_VERSION - 20)
        rows = connection.execute(
            """
            SELECT member.swimmer_id, member.eligibility_age
            FROM team_roster_members member
            JOIN team_rosters roster USING(team_roster_id)
            WHERE roster.season_id = 29 AND roster.course_type = 'short'
            ORDER BY member.swimmer_id
            """
        ).fetchall()
        self.assertEqual([(row[0], row[1]) for row in rows], [(1, 15), (2, 14)])
        self.assertIsNone(
            connection.execute(
                """
                SELECT 1 FROM team_rosters
                WHERE season_id = 30 AND course_type = 'short'
                """
            ).fetchone()
        )

    def test_version_17_migration_refuses_populated_bare_table(self) -> None:
        connection = sqlite3.connect(":memory:")
        initialize_control_schema(connection)
        set_schema_version(connection, 17)
        connection.execute("CREATE TABLE swimmers (swimmer_id INTEGER)")
        connection.execute("INSERT INTO swimmers VALUES (1)")
        connection.commit()

        with self.assertRaisesRegex(RuntimeError, r"swimmers \(1\)"):
            migrate_database(connection)
        self.assertEqual(get_schema_version(connection), 17)
        self.assertEqual(connection.execute("SELECT COUNT(*) FROM swimmers").fetchone()[0], 1)

    def test_failed_version_18_migration_rolls_back(self) -> None:
        with TemporaryDirectory() as tmpdir:
            migrations_dir = Path(tmpdir)
            (migrations_dir / "1.0.1+018_failure.sql").write_text(
                "DROP TABLE swimmers;\nTHIS IS NOT SQL;\n",
                encoding="utf-8",
            )
            connection = sqlite3.connect(":memory:")
            initialize_control_schema(connection)
            set_schema_version(connection, 17)
            connection.execute("CREATE TABLE swimmers (swimmer_id INTEGER)")
            connection.commit()

            with patch("swimresults.platform.schema.MIGRATIONS_DIR", migrations_dir):
                with self.assertRaises(sqlite3.OperationalError):
                    migrate_database(connection)

            self.assertEqual(get_schema_version(connection), 17)
            self.assertIsNotNone(
                connection.execute(
                    "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'swimmers'"
                ).fetchone()
            )

    def test_migration_and_ledger_roll_back_together(self) -> None:
        from swimresults.platform.migrations import run_migrations

        with TemporaryDirectory() as tmpdir:
            migrations_dir = Path(tmpdir)
            (migrations_dir / "1.0.1+018_probe.sql").write_text(
                "CREATE TABLE migration_probe (id INTEGER);\n", encoding="utf-8"
            )
            connection = sqlite3.connect(":memory:")
            set_schema_version(connection, 17)
            with patch(
                "swimresults.platform.migrations._insert_schema_version",
                side_effect=RuntimeError("interrupted ledger write"),
            ):
                with self.assertRaisesRegex(RuntimeError, "interrupted ledger write"):
                    run_migrations(connection, migrations_dir)
            self.assertEqual(get_schema_version(connection), 17)
            self.assertIsNone(
                connection.execute(
                    "SELECT 1 FROM sqlite_master WHERE name='migration_probe'"
                ).fetchone()
            )
            self.assertEqual(run_migrations(connection, migrations_dir), 1)
            self.assertEqual(get_schema_version(connection), 18)
            connection.close()

    def test_connect_results_db_requires_current_schema_and_installs_tenant_aliases(self) -> None:
        with TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "current.sqlite"
            connection = sqlite3.connect(db_path)
            configure_sqlite_runtime(connection)
            init_db(connection)
            connection.close()

            connection = connect_results_db(db_path, club_slug="fmc")
            try:
                self.assertEqual(connection.execute("PRAGMA journal_mode").fetchone()[0].lower(), "wal")
                self.assertEqual(connection.execute("PRAGMA foreign_keys").fetchone()[0], 1)
                self.assertEqual(connection.execute("PRAGMA busy_timeout").fetchone()[0], 5000)
                connection.execute(
                    """
                    INSERT INTO swimmers (
                        swimmer_id, name, gender, hometown, swimmer_age, roster_page,
                        roster_url, swimmer_url, last_seen_at, last_synced_at, last_error
                    ) VALUES (1, 'Alias Swimmer', 'M', NULL, 14, 0, '', '', '2026-08-09', NULL, NULL)
                    """
                )
                connection.commit()
                self.assertEqual(
                    connection.execute("SELECT name FROM swimmers").fetchone()[0],
                    "Alias Swimmer",
                )
            finally:
                connection.close()

    def test_version_22_database_applies_every_pending_migration(self) -> None:
        connection = sqlite3.connect(":memory:")
        connection.row_factory = sqlite3.Row
        configure_sqlite_runtime(connection)
        initialize_control_schema(connection)
        set_schema_version(connection, 22)

        self.assertEqual(migrate_database(connection), LATEST_SCHEMA_VERSION - 22)
        self.assertEqual(get_schema_version(connection), LATEST_SCHEMA_VERSION)
        connection.close()

    def test_retained_hy3_files_backfill_meet_event_eligibility(self) -> None:
        from tests.test_hy3_importer import (
            build_b1_line, build_d1_line, build_e1_line, build_e2_line,
        )

        source_file = Path(self.enterContext(TemporaryDirectory())) / "eligibility.hy3"
        source_file.write_text(
            "\n".join([
                build_b1_line(name="Senior Championships", start_date="03062025", end_date="03062025"),
                build_d1_line(source_member_number="12345", gender="F"),
                build_e1_line(member_number="12345", gender="F", low_age=0, high_age=109),
                build_e2_line(course="Y"),
                build_d1_line(source_member_number="67890", gender="M"),
                build_e1_line(member_number="67890", gender="M", low_age=0, high_age=109),
                build_e2_line(course="Y"),
            ]) + "\n",
            encoding="ascii",
        )
        connection = sqlite3.connect(":memory:")
        configure_sqlite_runtime(connection)
        from swimresults.platform.migrations import run_migrations
        from swimresults.platform.schema import MIGRATIONS_DIR
        initialize_control_schema(connection)
        run_migrations(connection, MIGRATIONS_DIR, through_version=28)
        connection.execute(
            """
            INSERT INTO clubs (
                slug, namespace_slug, display_name, team_codes, coach_email_domains,
                is_default, created_at, updated_at, created_by
            ) VALUES ('fmc', 'fmc', 'FMC', 'FMC', '', 1, 'now', 'now', 'test')
            """
        )
        connection.commit()
        provision_legacy(connection, "fmc", include_results_tables=True, include_hy3_tables=True)
        connection.execute(
            """
            INSERT INTO swimmers (
                swimmer_id, name, gender, hometown, swimmer_age, roster_page,
                roster_url, swimmer_url, last_seen_at, last_synced_at, last_error
            ) VALUES (1, 'Backfill Swimmer', 'F', NULL, 17, 0, '', '', 'now', NULL, NULL)
            """
        )
        connection.execute(
            """
            INSERT INTO swimmer_meets (
                swimmer_id, meet_id, meet_name, meet_date, meet_url, source_url
            ) VALUES (1, 10, 'Senior Championships', '2025-03-06', '', ?)
            """,
            (str(source_file),),
        )
        connection.execute(
            """
            INSERT INTO results (
                swimmer_id, meet_id, season_id, swimmer_age, event_age, event_id,
                event_name, event_course, event_distance, event_stroke, num_legs,
                round_name, time_text, time_seconds, place_text, improvement_text,
                flags, result_url, source_url
            ) VALUES (
                1, 10, 28, 17, NULL, '1|100|Y|1', '100 FR', 'Y', 100, '1', 1,
                'Finals', '50.00', 50.0, NULL, NULL, NULL, '', ?
            )
            """,
            (str(source_file),),
        )
        connection.execute(
            "DELETE FROM roster_data_migration_markers WHERE marker_name = 'imported-meet-event-eligibility-v1'"
        )
        connection.commit()

        _backfill_tenant_meet_event_eligibility(connection)

        rows = connection.execute(
            """
            SELECT gender, low_age, high_age
            FROM club_fmc__imported_meet_event_eligibility
            ORDER BY gender
            """
        ).fetchall()
        self.assertEqual([tuple(row) for row in rows], [("F", 0, 109), ("M", 0, 109)])
        connection.close()

    def test_latest_schema_version_is_detected_from_migration_files(self) -> None:
        migrations_dir = Path("migrations/results")
        self.assertEqual(LATEST_SCHEMA_VERSION, latest_migration_version(migrations_dir))
        self.assertEqual(LATEST_SCHEMA_LABEL, latest_migration_label(migrations_dir))
        self.assertEqual(LATEST_SCHEMA_LABEL, "1.19.0")
        self.assertEqual(
            migration_label_for_version(migrations_dir, 29), "1.7.0"
        )
        self.assertEqual(
            [version for version, _path in migration_files(migrations_dir)],
            list(range(17, LATEST_SCHEMA_VERSION + 1)),
        )

    def test_semantic_rename_does_not_replay_an_applied_ledger(self) -> None:
        from swimresults.platform.migrations import run_migrations

        connection = sqlite3.connect(":memory:")
        set_schema_version(connection, LATEST_SCHEMA_VERSION)
        self.assertEqual(run_migrations(connection, Path("migrations/results")), 0)
        self.assertEqual(get_schema_version(connection), LATEST_SCHEMA_VERSION)
        connection.close()

    def test_connect_results_db_rejects_unmigrated_database(self) -> None:
        with TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "old.sqlite"
            sqlite3.connect(db_path).close()
            with self.assertRaisesRegex(RuntimeError, "swimresults-migrate"):
                connect_results_db(db_path)
            connection = sqlite3.connect(db_path)
            self.assertIsNone(
                connection.execute(
                    "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'schema_version'"
                ).fetchone()
            )
            connection.close()


if __name__ == "__main__":
    unittest.main()
