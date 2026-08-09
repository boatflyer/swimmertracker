import sqlite3
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from infra.club_namespace import install_club_namespace
from infra.database import connect_results_db, configure_sqlite_runtime
from infra.migrations import get_schema_version, set_schema_version
from infra.schema import (
    LATEST_SCHEMA_VERSION,
    TENANT_TABLES,
    initialize_control_schema,
    migrate_database,
)


class InfraDatabaseTests(unittest.TestCase):
    def test_fresh_database_installs_current_control_schema(self) -> None:
        connection = sqlite3.connect(":memory:")
        configure_sqlite_runtime(connection)

        self.assertEqual(migrate_database(connection), 2)
        self.assertEqual(get_schema_version(connection), LATEST_SCHEMA_VERSION)
        tables = {
            row[0]
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
        self.assertTrue({"clubs", "coach_accounts", "audit_logs"}.issubset(tables))
        self.assertFalse(set(TENANT_TABLES).intersection(tables))
        self.assertEqual(migrate_database(connection), 0)

    def test_version_17_migration_preserves_tenant_rows_and_drops_empty_bare_tables(self) -> None:
        with TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "version17.sqlite"
            connection = sqlite3.connect(db_path)
            initialize_control_schema(connection)
            set_schema_version(connection, 17)
            install_club_namespace(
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

            self.assertEqual(migrate_database(connection), 1)
            self.assertEqual(get_schema_version(connection), LATEST_SCHEMA_VERSION)
            tables = {
                row[0]
                for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
            }
            self.assertFalse(set(TENANT_TABLES).intersection(tables))
            self.assertEqual(
                connection.execute("SELECT name FROM club_fmc__swimmers WHERE swimmer_id = 1").fetchone()[0],
                "Migration Swimmer",
            )
            connection.close()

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
            (migrations_dir / "018_failure.sql").write_text(
                "DROP TABLE swimmers;\nTHIS IS NOT SQL;\n",
                encoding="utf-8",
            )
            connection = sqlite3.connect(":memory:")
            initialize_control_schema(connection)
            set_schema_version(connection, 17)
            connection.execute("CREATE TABLE swimmers (swimmer_id INTEGER)")
            connection.commit()

            with patch("infra.schema.MIGRATIONS_DIR", migrations_dir):
                with self.assertRaises(sqlite3.OperationalError):
                    migrate_database(connection)

            self.assertEqual(get_schema_version(connection), 17)
            self.assertIsNotNone(
                connection.execute(
                    "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'swimmers'"
                ).fetchone()
            )

    def test_connect_results_db_requires_current_schema_and_installs_tenant_aliases(self) -> None:
        with TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "current.sqlite"
            connection = sqlite3.connect(db_path)
            configure_sqlite_runtime(connection)
            migrate_database(connection)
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
                    connection.execute("SELECT name FROM club_fmc__swimmers").fetchone()[0],
                    "Alias Swimmer",
                )
            finally:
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
