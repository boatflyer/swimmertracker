from __future__ import annotations

from datetime import date
import sqlite3
from swimresults.shared.season import dashboard_season_id_for_date, course_type_for_date
import unittest

from swimresults.results.relays.service import build_relay_payload
from tests._test_data import init_db


class RelayServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.connection = sqlite3.connect(":memory:")
        self.connection.row_factory = sqlite3.Row
        init_db(self.connection)
        self.result_serial = 0
        self.connection.execute(
            "INSERT INTO team_rosters (team_roster_id, name, roster_kind, season_id, course_type, "
            "owner_only, created_at, created_by, updated_at, updated_by) "
            "VALUES (2, 'Relay roster', 'seasonal', ?, ?, 0, 'now', 'test', 'now', 'test')",
            (dashboard_season_id_for_date(date.today()), course_type_for_date(date.today())))
        for swimmer_id, name in ((1, "Alex Same"), (2, "Alex Same"), (3, "Casey Three"), (4, "Drew Four")):
            self.add_swimmer(swimmer_id, name)
            self.connection.execute(
                "INSERT INTO team_roster_members "
                "(team_roster_id, swimmer_id, added_at, added_by, updated_at, updated_by) "
                "VALUES (2, ?, 'now', 'test', 'now', 'test')", (swimmer_id,))
            self.connection.execute(
                "INSERT INTO swimmer_meets "
                "(swimmer_id, meet_id, meet_name, meet_date, meet_url, source_url) "
                "VALUES (?, 1, 'Season Meet', '2026-01-10', 'fixture://meet', 'fixture://relay')",
                (swimmer_id,))
            self.add_result(swimmer_id, 1, 29, 29.0 + swimmer_id)
            self.add_result(swimmer_id, 1, 29, 39.0 + swimmer_id, course='L')
        self.connection.commit()

    def add_swimmer(self, swimmer_id, name):
        self.connection.execute(
            "INSERT INTO swimmers (swimmer_id, name, gender, swimmer_age, roster_page, "
            "roster_url, swimmer_url, last_seen_at) VALUES (?, ?, 'F', 15, 1, '', '', 'now')",
            (swimmer_id, name))

    def add_result(self, swimmer_id, meet_id, season_id, seconds, *, course='Y',
                   time_text=None, flags=None, origin='official', updated_at=None):
        self.result_serial += 1
        self.connection.execute(
            "INSERT INTO results (swimmer_id, meet_id, season_id, event_id, event_name, "
            "event_stroke, event_course, event_distance, num_legs, time_seconds, time_text, "
            "flags, origin, updated_at, source_url) "
            "VALUES (?, ?, ?, ?, ?, '1', ?, 50, 1, ?, ?, ?, ?, ?, ?)",
            (swimmer_id, meet_id, season_id, str(self.result_serial), f'50 {course} Free', course,
             seconds, str(seconds) if time_text is None else time_text, flags, origin, updated_at,
             f'fixture://relay/{self.result_serial}' if origin == 'official' else None))

    def tearDown(self) -> None:
        self.connection.close()

    def test_course_filter_and_lead_off_projection_are_correct(self) -> None:
        short_course = build_relay_payload(
            self.connection,
            gender="F",
            age_group="15-16",
            relay_type="200_free",
            course="Y",
        )
        long_course = build_relay_payload(
            self.connection,
            gender="F",
            age_group="15-16",
            relay_type="200_free",
            course="LCM",
        )

        self.assertEqual(short_course["filters"]["course"], "SCY")
        self.assertEqual(long_course["filters"]["course"], "LCM")
        self.assertEqual(short_course["optimal"]["total_seconds"], 124.5)
        self.assertEqual(long_course["optimal"]["total_seconds"], 164.5)
        self.assertEqual(short_course["optimal"]["legs"][0]["time_seconds"], 31.0)
        self.assertEqual(short_course["optimal"]["legs"][1]["time_seconds"], 31.5)
        self.assertEqual(len({leg["swimmer_id"] for leg in short_course["optimal"]["legs"]}), 4)

    def test_invalid_course_and_relay_are_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "valid course"):
            build_relay_payload(
                self.connection,
                    gender="F",
                age_group="15-16",
                relay_type="200_free",
                course="OPEN WATER",
            )
        with self.assertRaisesRegex(ValueError, "valid relay"):
            build_relay_payload(
                self.connection,
                    gender="F",
                age_group="15-16",
                relay_type="not-a-relay",
                course="Y",
            )

    def test_all_history_best_times_but_only_exact_current_roster(self):
        from swimresults.results.relays.repository import fetch_relay_rows
        self.add_swimmer(5, "Former Swimmer")
        self.add_result(5, 1, 20, 10, time_text="10.00")
        for season, seconds, time_text in [(20, 25, '25.00'), (30, 28, '28.00'), (30, 0, 'DQ'), (30, -1, 'NS')]:
            self.add_result(1, 1, season, seconds, time_text=time_text)
        rows = fetch_relay_rows(self.connection, gender='F', age_group='15-16', distance=50, course_aliases=('Y',))
        self.assertEqual(len(rows), 4)
        self.assertEqual(rows[0]['time_seconds'], 25)
        self.assertEqual({row['swimmer_id'] for row in rows}, {1, 2, 3, 4})
        self.connection.execute("DELETE FROM team_roster_members WHERE swimmer_id = 4")
        payload = build_relay_payload(self.connection, gender='F', age_group='15-16', relay_type='200_free', course='Y')
        self.assertIsNone(payload['optimal']['total_seconds'])
        self.connection.execute("UPDATE team_rosters SET season_id = 1 WHERE roster_kind = 'seasonal'")
        self.assertEqual(fetch_relay_rows(self.connection, gender='F', age_group='15-16', distance=50, course_aliases=('Y',)), [])

    def test_relay_query_output_does_not_grow_with_history(self):
        from swimresults.results.relays.repository import fetch_relay_rows
        for _ in range(5000):
            self.add_result(1, 1, 10, 45, time_text='45.00')
        self.assertEqual(self.connection.execute("SELECT count(*) FROM results").fetchone()[0], 5008)
        rows = fetch_relay_rows(self.connection, gender='F', age_group='15-16', distance=50, course_aliases=('Y',))
        self.assertEqual(len(rows), 4)
        self.assertEqual(rows[0]['time_seconds'], 30)

    def test_manual_previous_best_is_a_relay_time_and_dq_is_not(self):
        from swimresults.results.relays.repository import fetch_relay_rows

        self.add_result(1, None, 28, 10.0, time_text='10.00', origin='manual', updated_at='2025-09-01')
        self.add_result(1, None, 29, 20.0, time_text='20.00', origin='manual', updated_at='2026-09-01')
        self.add_result(2, 2, 29, 1.0, time_text='1.00', flags='DQ')
        self.add_result(1, 1, 30, 1.0, time_text='1.00', flags='DQ')

        rows = fetch_relay_rows(
            self.connection,
            gender='F',
            age_group='15-16',
            distance=50,
            course_aliases=('Y',),
        )

        swimmer_one = next(row for row in rows if row['swimmer_id'] == 1)
        swimmer_two = next(row for row in rows if row['swimmer_id'] == 2)
        self.assertEqual(swimmer_one['time_seconds'], 20.0)
        self.assertIsNone(swimmer_one['meet_name'])
        self.assertEqual(swimmer_one['is_manual_pb'], 1)
        self.assertEqual(swimmer_two['time_seconds'], 31.0)

        self.add_result(1, 1, 30, 20.0, time_text='20.00')
        superseded = fetch_relay_rows(
            self.connection,
            gender='F',
            age_group='15-16',
            distance=50,
            course_aliases=('Y',),
        )
        swimmer_one = next(row for row in superseded if row['swimmer_id'] == 1)
        self.assertEqual(swimmer_one['time_seconds'], 20.0)
        self.assertEqual(swimmer_one['is_manual_pb'], 0)
