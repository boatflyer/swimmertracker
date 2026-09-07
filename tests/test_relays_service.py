from __future__ import annotations

import sqlite3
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
                meet_id INTEGER NOT NULL,
                season_id INTEGER NOT NULL,
                event_stroke TEXT NOT NULL,
                event_course TEXT NOT NULL,
                event_distance INTEGER NOT NULL,
                num_legs INTEGER NOT NULL,
                time_seconds REAL,
                time_text TEXT
            );
            CREATE TABLE swimmer_meets (
                swimmer_id INTEGER NOT NULL,
                meet_id INTEGER NOT NULL,
                meet_name TEXT,
                meet_date TEXT
            );
            """
        )
        for swimmer_id, name in ((1, "Alex Same"), (2, "Alex Same"), (3, "Casey Three"), (4, "Drew Four")):
            self.connection.execute(
                "INSERT INTO swimmers VALUES (?, ?, 'F', 15, NULL)",
                (swimmer_id, name),
            )
            self.connection.execute(
                "INSERT INTO swimmer_meets VALUES (?, 1, 'Season Meet', '2026-01-10')",
                (swimmer_id,),
            )
            self.connection.execute(
                "INSERT INTO results VALUES (?, 1, 29, '1', 'Y', 50, 1, ?, ?)",
                (swimmer_id, 29.0 + swimmer_id, str(29.0 + swimmer_id)),
            )
            self.connection.execute(
                "INSERT INTO results VALUES (?, 1, 29, '1', 'L', 50, 1, ?, ?)",
                (swimmer_id, 39.0 + swimmer_id, str(39.0 + swimmer_id)),
            )
        self.connection.commit()

    def tearDown(self) -> None:
        self.connection.close()

    def test_course_filter_and_lead_off_projection_are_correct(self) -> None:
        short_course = build_relay_payload(
            self.connection,
            season_id=29,
            gender="F",
            age_group="15-16",
            relay_type="200_free",
            course="Y",
        )
        long_course = build_relay_payload(
            self.connection,
            season_id=29,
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
                season_id=29,
                gender="F",
                age_group="15-16",
                relay_type="200_free",
                course="OPEN WATER",
            )
        with self.assertRaisesRegex(ValueError, "valid relay"):
            build_relay_payload(
                self.connection,
                season_id=29,
                gender="F",
                age_group="15-16",
                relay_type="not-a-relay",
                course="Y",
            )
