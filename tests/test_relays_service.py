from __future__ import annotations

from datetime import date
import sqlite3
from swimresults.shared.season import dashboard_season_id_for_date, course_type_for_date
import unittest

from swimresults.results.relays.service import build_relay_payload


class RelayServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.connection = sqlite3.connect(":memory:")
        self.connection.row_factory = sqlite3.Row
        self.connection.executescript(
            """
            CREATE TABLE swimmers (
                swimmer_id INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                gender TEXT NOT NULL,
                swimmer_age INTEGER,
                last_error TEXT
            );
            CREATE TABLE results (
                swimmer_id INTEGER NOT NULL,
                meet_id INTEGER,
                season_id INTEGER NOT NULL,
                event_stroke TEXT NOT NULL,
                event_course TEXT NOT NULL,
                event_distance INTEGER NOT NULL,
                num_legs INTEGER NOT NULL,
                time_seconds REAL,
                time_text TEXT,
                flags TEXT,
                origin TEXT NOT NULL,
                updated_at TEXT
            );
            CREATE TABLE team_rosters (team_roster_id INTEGER PRIMARY KEY, roster_kind TEXT, season_id INTEGER, course_type TEXT);
            CREATE TABLE team_roster_members (team_roster_id INTEGER, swimmer_id INTEGER);
            CREATE TABLE swimmer_meets (
                swimmer_id INTEGER NOT NULL,
                meet_id INTEGER NOT NULL,
                meet_name TEXT,
                meet_date TEXT
            );
            """
        )
        self.connection.execute("INSERT INTO team_rosters VALUES (1, 'seasonal', ?, ?)",
            (dashboard_season_id_for_date(date.today()), course_type_for_date(date.today())))
        for swimmer_id, name in ((1, "Alex Same"), (2, "Alex Same"), (3, "Casey Three"), (4, "Drew Four")):
            self.connection.execute("INSERT INTO team_roster_members VALUES (1, ?)", (swimmer_id,))
            self.connection.execute(
                "INSERT INTO swimmers VALUES (?, ?, 'F', 15, NULL)",
                (swimmer_id, name),
            )
            self.connection.execute(
                "INSERT INTO swimmer_meets VALUES (?, 1, 'Season Meet', '2026-01-10')",
                (swimmer_id,),
            )
            self.connection.execute(
                "INSERT INTO results VALUES (?, 1, 29, '1', 'Y', 50, 1, ?, ?, NULL, 'official', NULL)",
                (swimmer_id, 29.0 + swimmer_id, str(29.0 + swimmer_id)),
            )
            self.connection.execute(
                "INSERT INTO results VALUES (?, 1, 29, '1', 'L', 50, 1, ?, ?, NULL, 'official', NULL)",
                (swimmer_id, 39.0 + swimmer_id, str(39.0 + swimmer_id)),
            )
        self.connection.commit()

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
        self.connection.execute("INSERT INTO swimmers VALUES (5, 'Former Swimmer', 'F', 15, NULL)")
        self.connection.execute("INSERT INTO results VALUES (5, 1, 20, '1', 'Y', 50, 1, 10, '10.00', NULL, 'official', NULL)")
        self.connection.executemany("INSERT INTO results VALUES (1, 1, ?, '1', 'Y', 50, 1, ?, ?, NULL, 'official', NULL)",
            [(20, 25, '25.00'), (30, 28, '28.00'), (30, 0, 'DQ'), (30, -1, 'NS')])
        rows = fetch_relay_rows(self.connection, gender='F', age_group='15-16', distance=50, course_aliases=('Y',))
        self.assertEqual(len(rows), 4)
        self.assertEqual(rows[0]['time_seconds'], 25)
        self.assertEqual({row['swimmer_id'] for row in rows}, {1, 2, 3, 4})
        self.connection.execute("DELETE FROM team_roster_members WHERE swimmer_id = 4")
        payload = build_relay_payload(self.connection, gender='F', age_group='15-16', relay_type='200_free', course='Y')
        self.assertIsNone(payload['optimal']['total_seconds'])
        self.connection.execute("UPDATE team_rosters SET season_id = 1")
        self.assertEqual(fetch_relay_rows(self.connection, gender='F', age_group='15-16', distance=50, course_aliases=('Y',)), [])

    def test_relay_query_output_does_not_grow_with_history(self):
        from swimresults.results.relays.repository import fetch_relay_rows
        self.connection.executemany("INSERT INTO results VALUES (1, 1, 10, '1', 'Y', 50, 1, 45, '45.00', NULL, 'official', NULL)", [()] * 5000)
        rows = fetch_relay_rows(self.connection, gender='F', age_group='15-16', distance=50, course_aliases=('Y',))
        self.assertEqual(len(rows), 4)
        self.assertEqual(rows[0]['time_seconds'], 30)

    def test_manual_previous_best_is_a_relay_time_and_dq_is_not(self):
        from swimresults.results.relays.repository import fetch_relay_rows

        self.connection.execute(
            "INSERT INTO results VALUES (1, NULL, 28, '1', 'Y', 50, 1, 10.0, '10.00', NULL, 'manual', '2025-09-01')"
        )
        self.connection.execute(
            "INSERT INTO results VALUES (1, NULL, 29, '1', 'Y', 50, 1, 20.0, '20.00', NULL, 'manual', '2026-09-01')"
        )
        self.connection.execute(
            "INSERT INTO results VALUES (2, 2, 29, '1', 'Y', 50, 1, 1.0, '1.00', 'DQ', 'official', NULL)"
        )
        self.connection.execute(
            "INSERT INTO results VALUES (1, 1, 30, '1', 'Y', 50, 1, 1.0, '1.00', 'DQ', 'official', NULL)"
        )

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

        self.connection.execute(
            "INSERT INTO results VALUES (1, 1, 30, '1', 'Y', 50, 1, 20.0, '20.00', NULL, 'official', NULL)"
        )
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
