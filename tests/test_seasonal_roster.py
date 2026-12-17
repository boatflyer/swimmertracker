from __future__ import annotations

import json
import sqlite3
import unittest
from datetime import date
from tempfile import TemporaryDirectory
from unittest.mock import patch

from tests._synthetic_roster import write_roster
from pathlib import Path

from swimresults.platform.schema import LATEST_SCHEMA_VERSION, migrate_database
from swimresults.athletes.rosters.repository import fetch_season_roster, fetch_swimmer_archive_status, list_archive_members, list_current_season_members, list_known_season_rosters, list_season_members
from swimresults.athletes.rosters.service import ArchivedIdentityError, archive_swimmer, current_course_type, current_season_id, remove_current_roster_swimmers, save_current_season
from swimresults.shared.season import dashboard_season_id_for_date, meet_season_id_for_date
from swimresults.shared.roster_scope import active_swimmer_filter_sql
from swimresults.shared.time_utils import age_on_date
from swimresults.athletes.rosters.file import RosterMember
from swimresults.athletes.rosters.file import parse_roster_file


def _connection(path: str | Path = ":memory:", *, club_slug: str = "fmc") -> sqlite3.Connection:
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    from tests._test_data import init_db
    init_db(connection, club_slug=club_slug)
    return connection


def _legacy_connection():
    from tests._legacy import legacy_database
    from swimresults.platform.legacy_namespace import install_club_namespace
    connection = sqlite3.connect(':memory:')
    connection.row_factory = sqlite3.Row
    legacy_database(connection,24)
    install_club_namespace(connection,'fmc',include_results_tables=True,include_hy3_tables=True)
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
    def test_copying_forward_does_not_archive_or_hide_source_roster_members(self) -> None:
        connection = _connection()
        _insert_swimmer(connection, 1, "Alice Example", "F", "ALICE12345678")
        _insert_swimmer(connection, 2, "Beth Example", "F", "BETH12345678")
        connection.execute(
            """
            INSERT INTO team_rosters (
                name, roster_kind, season_id, course_type, owner_only,
                created_at, created_by, updated_at, updated_by
            ) VALUES ('2025-2026 Long Course', 'seasonal', 29, 'long', 0,
                      '2026-08-09', 'test', '2026-08-09', 'test')
            """
        )
        source_roster_id = connection.execute(
            "SELECT team_roster_id FROM team_rosters WHERE season_id = 29 AND course_type = 'long'"
        ).fetchone()[0]
        connection.executemany(
            """
            INSERT INTO team_roster_members (
                team_roster_id, swimmer_id, eligibility_age,
                added_at, added_by, updated_at, updated_by
            ) VALUES (?, ?, 12, '2026-08-09', 'test', '2026-08-09', 'test')
            """,
            [(source_roster_id, 1), (source_roster_id, 2)],
        )
        connection.commit()

        saved = save_current_season(
            connection,
            season_id=30,
            course_type_value="short",
            actor="coach@example.com",
            mode="copy",
            source_season_id=29,
            source_course_type="long",
            retained_swimmer_ids=(1,),
            timestamp="2026-08-10T00:00:00+00:00",
        )

        self.assertEqual(saved["active_count"], 1)
        self.assertEqual(saved["removed"], 0)
        self.assertFalse(fetch_swimmer_archive_status(connection, 2))
        self.assertEqual(
            {row["swimmer_id"] for row in list_season_members(connection, 29, "long")},
            {1, 2},
        )
        connection.close()

    def test_known_rosters_order_long_course_before_short_course_within_season(self) -> None:
        connection = _connection()
        connection.executemany(
            """
            INSERT INTO team_rosters (
                name, roster_kind, season_id, course_type, owner_only,
                created_at, created_by, updated_at, updated_by
            ) VALUES (?, 'seasonal', ?, ?, 0, '2026-08-09', 'test', '2026-08-09', 'test')
            """,
            [
                ("2025-2026 Long Course", 29, "long"),
                ("2025-2026 Short Course", 29, "short"),
                ("2024-2025 Long Course", 28, "long"),
            ],
        )
        connection.commit()

        self.assertEqual(
            [(row["season_id"], row["course_type"]) for row in list_known_season_rosters(connection)],
            [(29, "long"), (29, "short"), (28, "long")],
        )
        connection.close()

    def test_migration_025_restores_over_18_members_to_official_and_proven_copy(self) -> None:
        connection = _legacy_connection()
        resources = Path(self.enterContext(TemporaryDirectory()))
        roster_path = write_roster(resources / "FMC_LCM_2026_Roster.xlsx")
        self.enterContext(patch("swimresults.platform.schema.RESOURCES_DIR", resources))
        workbook_members = [
            member
            for member in parse_roster_file(
                roster_path,
                swimmers_only=True,
            )
            if member.birthday
            and member.id_card_number
        ]
        under_19_members = [
            member
            for member in workbook_members
            if age_on_date(member.birthday, date(2026, 7, 31)) <= 18
        ]
        self.assertEqual(len(workbook_members), 284)
        self.assertEqual(len(under_19_members), 276)
        for swimmer_id, member in enumerate(workbook_members, start=1):
            _insert_swimmer(
                connection,
                swimmer_id,
                member.full_name,
                member.gender,
                member.id_card_number,
            )
        connection.executemany(
            """
            INSERT INTO team_rosters (
                name, roster_kind, season_id, course_type, owner_only,
                created_at, created_by, updated_at, updated_by
            ) VALUES (?, 'seasonal', ?, ?, 0, '2026-08-09', 'test', '2026-08-09', 'test')
            """,
            [
                ("2024-2025 Short Course", 28, "short"),
                ("2025-2026 Long Course", 29, "long"),
                ("2026-2027 Short Course", 30, "short"),
            ],
        )
        roster_ids = {
            (int(row["season_id"]), str(row["course_type"])): int(row["team_roster_id"])
            for row in connection.execute(
                "SELECT team_roster_id, season_id, course_type FROM team_rosters WHERE roster_kind = 'seasonal'"
            ).fetchall()
        }
        workbook_swimmer_ids = tuple(range(1, len(workbook_members) + 1))
        under_19_swimmer_ids = tuple(
            swimmer_id
            for swimmer_id, member in enumerate(workbook_members, start=1)
            if age_on_date(member.birthday, date(2026, 7, 31)) <= 18
        )
        connection.execute(
            """
            INSERT INTO team_roster_members (
                team_roster_id, swimmer_id, eligibility_age,
                added_at, added_by, updated_at, updated_by
            ) VALUES (?, ?, 12, '2026-08-09', 'test', '2026-08-09', 'test')
            """,
            (roster_ids[(28, "short")], workbook_swimmer_ids[-1]),
        )
        connection.executemany(
            """
            INSERT INTO team_roster_members (
                team_roster_id, swimmer_id, eligibility_age,
                added_at, added_by, updated_at, updated_by
            ) VALUES (?, ?, 12, '2026-08-09', 'test', '2026-08-09', 'test')
            """,
            [
                (roster_ids[(29, "long")], swimmer_id)
                for swimmer_id in under_19_swimmer_ids
            ] + [
                (roster_ids[(30, "short")], swimmer_id)
                for swimmer_id in under_19_swimmer_ids
            ],
        )
        connection.execute(
            """
            INSERT INTO audit_logs (
                occurred_at, level, category, action, description, club_slug,
                actor_type, metadata_json
            ) VALUES ('2026-08-09', 'info', 'membership', 'season.roster_saved',
                      'Saved roster', 'fmc', 'coach', ?)
            """,
            (json.dumps({"season_id": 30, "active_count": 325, "archived": 0}),),
        )
        connection.execute("DELETE FROM schema_version WHERE version >= 25")
        connection.execute(
            "DELETE FROM roster_data_migration_markers WHERE marker_name = 'official-fmc-2025-2026-long-roster-v4'"
        )
        connection.commit()

        self.assertEqual(migrate_database(connection), LATEST_SCHEMA_VERSION - 24)
        from swimresults.platform.club_namespace import install_club_namespace
        install_club_namespace(connection,"fmc",include_results_tables=True,include_hy3_tables=True)

        long_ids = {
            int(row[0])
            for row in connection.execute(
                "SELECT swimmer_id FROM team_roster_members WHERE team_roster_id = ?",
                (roster_ids[(29, "long")],),
            ).fetchall()
        }
        current_ids = {
            int(row[0])
            for row in connection.execute(
                "SELECT swimmer_id FROM team_roster_members WHERE team_roster_id = ?",
                (roster_ids[(30, "short")],),
            ).fetchall()
        }
        self.assertEqual(long_ids, set(workbook_swimmer_ids))
        self.assertEqual(current_ids, set(workbook_swimmer_ids))
        self.assertEqual(
            connection.execute(
                "SELECT COUNT(*) FROM team_roster_members WHERE team_roster_id = ?",
                (roster_ids[(28, "short")],),
            ).fetchone()[0],
            1,
        )
        self.assertFalse(fetch_swimmer_archive_status(connection, workbook_swimmer_ids[-1]))
        connection.close()

    def test_migration_025_does_not_expand_a_modified_current_roster(self) -> None:
        connection = _legacy_connection()
        resources = Path(self.enterContext(TemporaryDirectory()))
        roster_path = write_roster(resources / "FMC_LCM_2026_Roster.xlsx")
        self.enterContext(patch("swimresults.platform.schema.RESOURCES_DIR", resources))
        workbook_members = [
            member
            for member in parse_roster_file(
                roster_path,
                swimmers_only=True,
            )
            if member.birthday and member.id_card_number
        ]
        for swimmer_id, member in enumerate(workbook_members, start=1):
            _insert_swimmer(connection, swimmer_id, member.full_name, member.gender, member.id_card_number)
        connection.execute(
            """
            INSERT INTO team_rosters (
                name, roster_kind, season_id, course_type, owner_only,
                created_at, created_by, updated_at, updated_by
            ) VALUES ('2026-2027 Short Course', 'seasonal', 30, 'short', 0,
                      '2026-08-09', 'test', '2026-08-09', 'test')
            """
        )
        current_roster_id = connection.execute(
            "SELECT team_roster_id FROM team_rosters WHERE season_id = 30 AND course_type = 'short'"
        ).fetchone()[0]
        retained_ids = [
            swimmer_id
            for swimmer_id, member in enumerate(workbook_members, start=1)
            if age_on_date(member.birthday, date(2026, 7, 31)) <= 18
        ][:-1]
        connection.executemany(
            """
            INSERT INTO team_roster_members (
                team_roster_id, swimmer_id, eligibility_age,
                added_at, added_by, updated_at, updated_by
            ) VALUES (?, ?, 12, '2026-08-09', 'test', '2026-08-09', 'test')
            """,
            [(current_roster_id, swimmer_id) for swimmer_id in retained_ids],
        )
        connection.execute(
            """
            INSERT INTO audit_logs (
                occurred_at, level, category, action, description, club_slug,
                actor_type, metadata_json
            ) VALUES ('2026-08-09', 'info', 'membership', 'season.roster_saved',
                      'Saved roster', 'fmc', 'coach', ?)
            """,
            (json.dumps({"season_id": 30, "active_count": 325, "archived": 0}),),
        )
        connection.execute("DELETE FROM schema_version WHERE version >= 25")
        connection.execute(
            "DELETE FROM roster_data_migration_markers WHERE marker_name = 'official-fmc-2025-2026-long-roster-v4'"
        )
        connection.commit()

        self.assertEqual(migrate_database(connection), LATEST_SCHEMA_VERSION - 24)
        from swimresults.platform.club_namespace import install_club_namespace
        install_club_namespace(connection,"fmc",include_results_tables=True,include_hy3_tables=True)
        current_ids = {
            int(row[0])
            for row in connection.execute(
                "SELECT swimmer_id FROM team_roster_members WHERE team_roster_id = ?",
                (current_roster_id,),
            ).fetchall()
        }
        self.assertEqual(current_ids, set(retained_ids))
        connection.close()

    def test_active_scope_uses_current_roster_or_latest_previous_roster(self) -> None:
        connection = _connection()
        for swimmer_id, name in ((1, "Alice Example"), (2, "Beth Example"), (3, "Cara Example")):
            _insert_swimmer(connection, swimmer_id, name, "F", f"SWIMMER{swimmer_id:07d}")

        def add_roster(season_id: int, selected_course: str, swimmer_ids: tuple[int, ...]) -> None:
            connection.execute(
                """
                INSERT INTO team_rosters (
                    name, roster_kind, season_id, course_type, owner_only,
                    created_at, created_by, updated_at, updated_by
                ) VALUES (?, 'seasonal', ?, ?, 0, '2026-08-10', 'test', '2026-08-10', 'test')
                """,
                (f"{season_id} {selected_course}", season_id, selected_course),
            )
            roster_id = connection.execute(
                """
                SELECT team_roster_id
                FROM team_rosters
                WHERE roster_kind = 'seasonal' AND season_id = ? AND course_type = ?
                """,
                (season_id, selected_course),
            ).fetchone()[0]
            connection.executemany(
                """
                INSERT INTO team_roster_members (
                    team_roster_id, swimmer_id, eligibility_age,
                    added_at, added_by, updated_at, updated_by
                ) VALUES (?, ?, 12, '2026-08-10', 'test', '2026-08-10', 'test')
                """,
                [(roster_id, swimmer_id) for swimmer_id in swimmer_ids],
            )

        add_roster(29, "short", (1,))
        add_roster(29, "long", (2,))
        connection.commit()

        active_sql, active_params = active_swimmer_filter_sql(
            connection,
            "s.swimmer_id",
            season_id=30,
            course_type="short",
        )
        fallback_ids = {
            row[0]
            for row in connection.execute(
                f"SELECT s.swimmer_id FROM swimmers s WHERE {active_sql}",
                active_params,
            ).fetchall()
        }
        self.assertEqual(fallback_ids, {2})

        add_roster(30, "short", (3,))
        connection.commit()
        active_sql, active_params = active_swimmer_filter_sql(
            connection,
            "s.swimmer_id",
            season_id=30,
            course_type="short",
        )
        current_ids = {
            row[0]
            for row in connection.execute(
                f"SELECT s.swimmer_id FROM swimmers s WHERE {active_sql}",
                active_params,
            ).fetchall()
        }
        self.assertEqual(current_ids, {3})

        active_sql, active_params = active_swimmer_filter_sql(
            connection,
            "s.swimmer_id",
            season_id=29,
        )
        season_ids = {
            row[0]
            for row in connection.execute(
                f"SELECT s.swimmer_id FROM swimmers s WHERE {active_sql}",
                active_params,
            ).fetchall()
        }
        self.assertEqual(season_ids, {1, 2})
        connection.close()

    def test_active_scope_is_empty_without_any_seasonal_roster(self) -> None:
        connection = _connection()
        _insert_swimmer(connection, 1, "Alice Example", "F", "ALICE12345678")
        active_sql, active_params = active_swimmer_filter_sql(connection, "s.swimmer_id")
        self.assertEqual(
            connection.execute(
                f"SELECT COUNT(*) FROM swimmers s WHERE {active_sql}",
                active_params,
            ).fetchone()[0],
            0,
        )
        connection.close()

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
        self.assertEqual(saved["removed"], 0)
        self.assertIsNotNone(fetch_season_roster(connection, season_id, "short"))
        self.assertEqual([row["swimmer_id"] for row in list_current_season_members(connection)], [1])
        self.assertFalse(fetch_swimmer_archive_status(connection, 2))
        self.assertEqual(connection.execute("SELECT COUNT(*) FROM results WHERE swimmer_id = 2").fetchone()[0], 1)
        self.assertEqual(list_archive_members(connection), [])
        connection.close()

    def test_remove_swimmer_changes_only_current_roster_membership_and_can_be_readded(self) -> None:
        connection = _connection()
        _insert_swimmer(connection, 1, "Alice Example", "F", "ALICE12345678")
        for season_id, selected_course in ((30, "short"), (29, "long")):
            connection.execute(
                """
                INSERT INTO team_rosters (
                    name, roster_kind, season_id, course_type, owner_only,
                    created_at, created_by, updated_at, updated_by
                ) VALUES (?, 'seasonal', ?, ?, 0, '2026-08-10', 'test', '2026-08-10', 'test')
                """,
                (f"{season_id} {selected_course}", season_id, selected_course),
            )
            roster_id = connection.execute(
                "SELECT team_roster_id FROM team_rosters WHERE season_id = ? AND course_type = ?",
                (season_id, selected_course),
            ).fetchone()[0]
            connection.execute(
                """
                INSERT INTO team_roster_members (
                    team_roster_id, swimmer_id, eligibility_age,
                    added_at, added_by, updated_at, updated_by
                ) VALUES (?, 1, 12, '2026-08-10', 'test', '2026-08-10', 'test')
                """,
                (roster_id,),
            )
        connection.execute(
            """
            INSERT INTO results (
                swimmer_id, meet_id, season_id, swimmer_age, event_age, event_id,
                event_name, event_course, event_distance, event_stroke, num_legs,
                round_name, time_text, time_seconds, result_url, source_url
            ) VALUES (1, 7, 29, 12, '11-12', '1|50|L|1', '50 L Free', 'L', 50,
                      '1', 1, 'Finals', '30.00', 30.0, 'hy3://result', '/tmp/result.hy3')
            """
        )
        connection.commit()

        self.assertEqual(remove_current_roster_swimmers(connection, {1}), {1})
        self.assertEqual(list_season_members(connection, 30, "short"), [])
        self.assertEqual([row["swimmer_id"] for row in list_season_members(connection, 29, "long")], [1])
        self.assertEqual(connection.execute("SELECT COUNT(*) FROM results WHERE swimmer_id = 1").fetchone()[0], 1)
        self.assertFalse(fetch_swimmer_archive_status(connection, 1))

        saved = save_current_season(
            connection,
            season_id=30,
            course_type_value="short",
            actor="coach@example.com",
            mode="edit",
            additions=[
                {
                    "first_name": "Alice",
                    "last_name": "Example",
                    "preferred_name": "",
                    "birth_date": "2013-01-01",
                    "gender": "F",
                    "usaswimming_id": "ALICE12345678",
                }
            ],
            timestamp="2026-08-11T00:00:00+00:00",
        )
        self.assertEqual(saved["active_count"], 1)
        self.assertEqual([row["swimmer_id"] for row in list_season_members(connection, 30, "short")], [1])
        self.assertFalse(fetch_swimmer_archive_status(connection, 1))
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


def test_roster_review_rolls_back_and_rejects_changed_membership():
    connection = _connection()
    try:
        _insert_swimmer(connection, 1, 'Alice Example', 'F', 'ALICE12345678')
        connection.commit()
        options = dict(season_id=current_season_id(), course_type_value=current_course_type(), actor='test',
            mode='upload', upload_members=[_member('Alice', 'Example', 'ALICE12345678'), _member('New', 'Swimmer', 'NEW1234567890')])
        preview = save_current_season(connection, **options, preview=True)
        assert preview['created'] == 1 and preview['updated'] == 1
        assert connection.execute('SELECT COUNT(*) FROM swimmers').fetchone()[0] == 1
        assert fetch_season_roster(connection, current_season_id(), current_course_type()) is None
        saved = save_current_season(connection, **options, expected_impact=preview['impact'])
        assert saved['active_count'] == 2
        options['mode'] = 'correction'
        options['upload_members'] = [_member('Alice', 'Example', 'ALICE12345678')]
        preview = save_current_season(connection, **options, preview=True)
        assert preview['removed'] == 1 and preview['retained'] == 1
        roster = fetch_season_roster(connection, current_season_id(), current_course_type())
        connection.execute('DELETE FROM team_roster_members WHERE team_roster_id = ? AND swimmer_id = 2', (roster['team_roster_id'],))
        connection.commit()
        import pytest
        with pytest.raises(ValueError, match='changed since review'):
            save_current_season(connection, **options, expected_impact=preview['impact'])
        assert connection.execute('SELECT COUNT(*) FROM swimmers').fetchone()[0] == 2
    finally:
        connection.close()
