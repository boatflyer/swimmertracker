from __future__ import annotations

import sqlite3
import unittest
from datetime import date
from tempfile import TemporaryDirectory
from pathlib import Path

from infra.club_namespace import install_club_namespace
from infra.database import configure_sqlite_runtime
from infra.schema import migrate_database
from seasonal_roster.repository import (
    fetch_season_roster,
    fetch_swimmer_archive_status,
    list_archive_members,
    list_current_season_members,
)
from seasonal_roster.service import (
    ArchivedIdentityError,
    archive_swimmer,
    current_course_type,
    current_season_id,
    save_current_season,
)
from shared.season import (
    dashboard_season_id_for_date,
    meet_season_id_for_date,
)
from swimmers.roster_file import RosterMember


def _connection(path: str | Path = ":memory:", *, club_slug: str = "fmc") -> sqlite3.Connection:
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    configure_sqlite_runtime(connection)
    migrate_database(connection)
    install_club_namespace(
        connection,
        club_slug,
        include_results_tables=True,
        include_hy3_tables=True,
    )
    return connection


def _insert_swimmer(connection: sqlite3.Connection, swimmer_id: int, name: str, gender: str, usas_id: str) -> None:
    first_name, last_name = name.split(" ", 1)
    connection.execute(
        """
        INSERT INTO swimmers (
            swimmer_id, name, gender, hometown, swimmer_age, roster_page,
            roster_url, swimmer_url, last_seen_at, last_synced_at, last_error,
            usaswimming_id
        ) VALUES (?, ?, ?, NULL, 12, 0, '', '', '2026-08-09', NULL, NULL, ?)
        """,
        (swimmer_id, name, gender, usas_id),
    )
    connection.execute(
        """
        INSERT INTO swimmer_identity_profiles (
            swimmer_id, first_name, last_name, preferred_name, birth_date, updated_at
        ) VALUES (?, ?, ?, '', ?, '2026-08-09')
        """,
        (swimmer_id, first_name, last_name, "2013-01-01"),
    )


def _member(first_name: str, last_name: str, usas_id: str, source_row: int = 2) -> RosterMember:
    return RosterMember(
        age=12,
        birthday="2013-01-01",
        gender="F",
        id_card_number=usas_id,
        first_name=first_name,
        last_name=last_name,
        roster="Senior",
        full_name=f"{first_name} {last_name}",
        is_swimmer=True,
        source_row=source_row,
    )


class SeasonalRosterTests(unittest.TestCase):
    def test_dashboard_and_meet_seasons_roll_over_on_different_dates(self) -> None:
        self.assertEqual(
            dashboard_season_id_for_date(date(2026, 7, 31)),
            dashboard_season_id_for_date(date(2026, 8, 1)) - 1,
        )
        self.assertEqual(
            meet_season_id_for_date(date(2026, 8, 31)),
            meet_season_id_for_date(date(2026, 9, 1)) - 1,
        )
        self.assertEqual(
            dashboard_season_id_for_date(date(2026, 8, 1)),
            meet_season_id_for_date(date(2026, 9, 1)),
        )

    def test_unconfigured_roster_is_empty_and_first_setup_does_not_archive_unknown_members(self) -> None:
        connection = _connection()
        _insert_swimmer(connection, 1, "Alice Example", "F", "ALICE12345678")
        _insert_swimmer(connection, 2, "Beth Example", "F", "BETH12345678")
        connection.execute(
            """
            INSERT INTO swimmer_meets (
                swimmer_id, meet_id, meet_name, meet_date, meet_url, source_url
            ) VALUES (2, 77, 'Spring Invite', '2026-03-18', '', '')
            """
        )
        connection.execute(
            """
            INSERT INTO results (
                swimmer_id, meet_id, season_id, swimmer_age, event_age, event_id,
                event_name, event_course, event_distance, event_stroke, num_legs,
                round_name, time_text, time_seconds, place_text, improvement_text,
                flags, result_url, source_url
            ) VALUES (2, 77, 29, 12, '11-12', '1|50|Y|1', '50 Y Free', 'Y', 50,
                      '1', 1, 'Finals', '32.00', 32.0, '1', NULL, 'PB', '', '')
            """
        )
        connection.commit()

        season_id = current_season_id()
        self.assertEqual(list_current_season_members(connection), [])
        saved = save_current_season(
            connection,
            season_id=season_id,
            course_type_value="short",
            actor="coach@example.com",
            mode="upload",
            upload_members=[_member("Alice", "Example", "ALICE12345678")],
            timestamp="2026-08-09T00:00:00+00:00",
        )

        self.assertEqual(saved["active_count"], 1)
        self.assertEqual(saved["archived"], 0)
        self.assertIsNotNone(fetch_season_roster(connection, season_id, "short"))
        self.assertEqual([row["swimmer_id"] for row in list_current_season_members(connection)], [1])
        self.assertFalse(fetch_swimmer_archive_status(connection, 2))
        self.assertEqual(connection.execute("SELECT COUNT(*) FROM results WHERE swimmer_id = 2").fetchone()[0], 1)
        self.assertEqual(list_archive_members(connection), [])
        connection.close()

    def test_setup_rolls_back_profiles_and_memberships_on_identity_conflict(self) -> None:
        connection = _connection()
        _insert_swimmer(connection, 1, "Alice Example", "F", "ALICE12345678")
        connection.commit()

        with self.assertRaisesRegex(ValueError, "appears more than once"):
            save_current_season(
                connection,
                season_id=current_season_id(),
                course_type_value="short",
                actor="coach@example.com",
                mode="upload",
                upload_members=[
                    _member("New", "Swimmer", "NEW1234567890"),
                    _member("Other", "Swimmer", "NEW1234567890", source_row=3),
                ],
            )

        self.assertEqual(
            connection.execute("SELECT COUNT(*) FROM team_rosters WHERE roster_kind = 'seasonal'").fetchone()[0],
            0,
        )
        self.assertIsNone(
            connection.execute(
                "SELECT 1 FROM swimmers WHERE usaswimming_id = 'NEW1234567890'"
            ).fetchone()
        )
        connection.close()

    def test_roster_correction_restores_matching_archived_swimmers(self) -> None:
        connection = _connection()
        _insert_swimmer(connection, 1, "Alice Example", "F", "ALICE12345678")
        _insert_swimmer(connection, 2, "Beth Example", "F", "BETH12345678")
        connection.commit()
        season_id = current_season_id()

        save_current_season(
            connection,
            season_id=season_id,
            course_type_value="short",
            actor="coach@example.com",
            mode="upload",
            upload_members=[_member("Alice", "Example", "ALICE12345678")],
            timestamp="2026-08-09T00:00:00+00:00",
        )
        self.assertTrue(
            archive_swimmer(
                connection,
                2,
                actor="owner@example.com",
                current_season_id=season_id,
                current_course_type="short",
            )
        )
        self.assertTrue(fetch_swimmer_archive_status(connection, 2))

        corrected = save_current_season(
            connection,
            season_id=season_id,
            course_type_value="short",
            actor="coach@example.com",
            mode="correction",
            upload_members=[
                _member("Alice", "Example", "ALICE12345678"),
                _member("Beth", "Example", "BETH12345678", source_row=3),
            ],
            timestamp="2026-08-10T00:00:00+00:00",
        )

        self.assertEqual(corrected["restored"], 1)
        self.assertFalse(fetch_swimmer_archive_status(connection, 2))
        self.assertEqual(
            {row["swimmer_id"] for row in list_current_season_members(connection)},
            {1, 2},
        )
        connection.close()

    def test_roster_correction_does_not_restore_archive_without_matching_usa_id(self) -> None:
        connection = _connection()
        _insert_swimmer(connection, 1, "Alice Example", "F", "ALICE12345678")
        _insert_swimmer(connection, 2, "Beth Example", "F", "BETH12345678")
        connection.commit()
        season_id = current_season_id()
        save_current_season(
            connection,
            season_id=season_id,
            course_type_value="short",
            actor="coach@example.com",
            mode="upload",
            upload_members=[_member("Alice", "Example", "ALICE12345678")],
        )
        self.assertTrue(
            archive_swimmer(
                connection,
                2,
                actor="owner@example.com",
                current_season_id=season_id,
                current_course_type="short",
            )
        )
        connection.execute("UPDATE swimmers SET usaswimming_id = NULL WHERE swimmer_id = 2")
        connection.commit()

        with self.assertRaisesRegex(ArchivedIdentityError, "matching USA Swimming ID"):
            save_current_season(
                connection,
                season_id=season_id,
                course_type_value="short",
                actor="coach@example.com",
                mode="correction",
                upload_members=[
                    _member("Alice", "Example", "ALICE12345678"),
                    _member("Beth", "Example", "BETH99999999", source_row=3),
                ],
            )

        self.assertTrue(fetch_swimmer_archive_status(connection, 2))
        self.assertEqual(
            {row["swimmer_id"] for row in list_current_season_members(connection)},
            {1},
        )
        connection.close()

    def test_short_and_long_course_rosters_are_distinct_with_full_labels(self) -> None:
        connection = _connection()
        _insert_swimmer(connection, 1, "Alice Example", "F", "ALICE12345678")
        connection.commit()
        season_id = current_season_id()

        save_current_season(
            connection,
            season_id=season_id,
            course_type_value="short",
            actor="coach@example.com",
            mode="upload",
            upload_members=[_member("Alice", "Example", "ALICE12345678")],
        )
        connection.execute(
            """
            INSERT INTO team_rosters (
                name, roster_kind, season_id, course_type, owner_only,
                created_at, created_by, updated_at, updated_by
            ) VALUES (?, 'seasonal', ?, 'long', 0, 'now', 'test', 'now', 'test')
            """,
            (f"{1996 + season_id}-{1997 + season_id} Long Course", season_id),
        )
        connection.commit()

        short_roster = fetch_season_roster(connection, season_id, "short")
        long_roster = fetch_season_roster(connection, season_id, "long")
        self.assertEqual(short_roster["name"], f"{1996 + season_id}-{1997 + season_id} Short Course")
        self.assertEqual(long_roster["name"], f"{1996 + season_id}-{1997 + season_id} Long Course")
        self.assertNotEqual(short_roster["team_roster_id"], long_roster["team_roster_id"])
        self.assertEqual(current_course_type(), "short")
        connection.close()

    def test_tenant_rosters_and_archive_rows_are_isolated(self) -> None:
        with TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "tenants.sqlite"
            fmc = _connection(db_path, club_slug="fmc")
            rise = _connection(db_path, club_slug="rise")
            _insert_swimmer(fmc, 1, "Fmc Swimmer", "F", "FMC1234567890")
            fmc.commit()
            _insert_swimmer(rise, 1, "Rise Swimmer", "M", "RISE1234567890")
            rise.commit()

            self.assertEqual(fmc.execute("SELECT name FROM swimmers").fetchone()[0], "Fmc Swimmer")
            self.assertEqual(rise.execute("SELECT name FROM swimmers").fetchone()[0], "Rise Swimmer")
            self.assertEqual(fmc.execute("SELECT COUNT(*) FROM team_rosters WHERE roster_kind = 'archive'").fetchone()[0], 1)
            self.assertEqual(rise.execute("SELECT COUNT(*) FROM team_rosters WHERE roster_kind = 'archive'").fetchone()[0], 1)
            fmc.close()
            rise.close()


if __name__ == "__main__":
    unittest.main()
