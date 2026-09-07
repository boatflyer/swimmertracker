from __future__ import annotations

import sqlite3
import unittest
from datetime import date

from shared.championship_calendar import (
    CHAMPIONSHIP_SOURCE_URL,
    age_filter_sql,
    age_for_context,
    championship_date_for_age_group,
    contexts_for_age_groups,
    group_metadata,
    resolve_age_group_context,
    standards_age_for_contexts,
)
from shared.time_utils import age_on_date


class ChampionshipCalendarTests(unittest.TestCase):
    def test_published_calendar_dates_and_course_mapping(self) -> None:
        winter_10 = championship_date_for_age_group(2024, "winter", "10")
        winter_11 = championship_date_for_age_group(2025, "winter", "11")
        summer_15 = championship_date_for_age_group(2026, "summer", "15-16")

        assert winter_10 is not None
        assert winter_11 is not None
        assert summer_15 is not None
        self.assertEqual((winter_10.first_day, winter_10.last_day), (date(2024, 3, 7), date(2024, 3, 10)))
        self.assertEqual((winter_11.first_day, winter_11.last_day), (date(2025, 3, 13), date(2025, 3, 16)))
        self.assertEqual((summer_15.first_day, summer_15.last_day), (date(2026, 7, 23), date(2026, 7, 26)))
        self.assertEqual(winter_10.kind, "published")
        self.assertEqual(winter_10.source, CHAMPIONSHIP_SOURCE_URL)

        scy = resolve_age_group_context("15-16", course="Y", cycle_year=2026)
        scm = resolve_age_group_context("15-16", course="S", cycle_year=2026)
        lcm = resolve_age_group_context("15-16", course="L", cycle_year=2026)
        self.assertEqual(scy.championship.cycle, "winter")
        self.assertEqual(scm.championship.cycle, "winter")
        self.assertEqual(lcm.championship.cycle, "summer")

    def test_future_winter_and_summer_predictions(self) -> None:
        expected = {
            (2027, "winter", "15-16"): date(2027, 3, 4),
            (2028, "winter", "10"): date(2028, 3, 4),
            (2027, "summer", "11"): date(2027, 7, 29),
            (2028, "summer", "17-18"): date(2028, 7, 20),
        }
        for (year, cycle, group), first_day in expected.items():
            championship = championship_date_for_age_group(year, cycle, group)
            assert championship is not None
            self.assertEqual(championship.first_day, first_day)
            self.assertEqual(championship.kind, "predicted")
            self.assertEqual(championship.source, CHAMPIONSHIP_SOURCE_URL)

    def test_first_day_age_boundary_and_staggered_membership(self) -> None:
        context = resolve_age_group_context("10", course="Y", cycle_year=2026)
        assert context.championship is not None
        first_day = context.championship.first_day
        birth_date = "2016-03-07"
        self.assertEqual(age_on_date(birth_date, first_day.replace(day=first_day.day - 1)), 9)
        self.assertEqual(age_for_context(birth_date, 9, context)[0], 10)
        self.assertEqual(age_for_context(birth_date, 9, context)[2], first_day.isoformat())

        contexts = contexts_for_age_groups(("10", "11"), course="Y", cycle_year=2026)
        overlapping = group_metadata("2015-03-08", 10, contexts)
        self.assertEqual(overlapping["current_groups"], ["10", "11"])
        self.assertIsNone(overlapping["group_age"])
        self.assertEqual(standards_age_for_contexts("2015-03-08", 10, contexts), 11)
        self.assertEqual(standards_age_for_contexts("2015-03-08", 10, tuple(reversed(contexts))), 11)

        gap = group_metadata("2011-03-06", 15, contexts_for_age_groups(("14", "15-16"), course="Y", cycle_year=2026))
        self.assertEqual(gap["current_groups"], [])

    def test_missing_dob_and_unknown_history_use_imported_age(self) -> None:
        context = resolve_age_group_context("15-16", course="Y", cycle_year=2023)
        self.assertIsNone(context.championship)
        self.assertEqual(context.basis_kind, "imported_age")
        metadata = group_metadata(None, 15, (context,))
        self.assertEqual(metadata["current_groups"], ["15-16"])
        self.assertEqual(metadata["group_age"], 15)
        self.assertEqual(metadata["group_basis_kind"], "imported_age")
        self.assertIsNone(metadata["group_basis_date"])

        connection = sqlite3.connect(":memory:")
        connection.execute("CREATE TABLE swimmers (swimmer_id INTEGER, swimmer_age INTEGER)")
        connection.execute("CREATE TABLE swimmer_identity_profiles (swimmer_id INTEGER, birth_date TEXT)")
        connection.executemany("INSERT INTO swimmers VALUES (?, ?)", [(1, 15), (2, 15)])
        connection.executemany(
            "INSERT INTO swimmer_identity_profiles VALUES (?, ?)",
            [(1, "2012-03-05"), (2, None)],
        )
        published_context = resolve_age_group_context("15-16", course="Y", cycle_year=2026)
        sql, params = age_filter_sql((published_context,))
        rows = connection.execute(
            f"SELECT s.swimmer_id FROM swimmers s LEFT JOIN swimmer_identity_profiles p ON p.swimmer_id = s.swimmer_id WHERE {sql}",
            params,
        ).fetchall()
        connection.close()
        self.assertEqual([row[0] for row in rows], [2])

    def test_over_18_group_uses_age_filter_without_youth_championship_dates(self) -> None:
        context = contexts_for_age_groups((">18",), course="Y", cycle_year=2026)[0]
        self.assertIsNone(context.championship)
        self.assertEqual(context.basis_kind, "imported_age")
        self.assertEqual(group_metadata("2007-01-01", 19, (context,))["current_groups"], [">18"])
        sql, params = age_filter_sql((context,))
        self.assertIn("swimmer_age >= ?", sql)
        self.assertEqual(params, [19])


if __name__ == "__main__":
    unittest.main()
