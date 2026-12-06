from __future__ import annotations
from contextlib import closing
import sqlite3
from swimresults.platform.database import connect_results_db
from tests.test_cleanup_workflows import populated

import unittest
from unittest.mock import patch

from swimresults.athletes.service import fetch_swimmer_detail, fetch_swimmer_summaries
from swimresults.shared.result_flags import eligible_result_sql


class SwimmerServiceTests(unittest.TestCase):
    def test_sql_eligibility_keeps_unflagged_swims_and_excludes_dq_tokens(self):
        with closing(sqlite3.connect(":memory:")) as db:
            db.execute("CREATE TABLE swims (id INTEGER PRIMARY KEY, flags TEXT)")
            db.executemany("INSERT INTO swims (flags) VALUES (?)", (
                (None,), ("",), ("PB",), ("DQ",), ("pb, d q",), ("DQX",),
            ))
            rows = db.execute(
                f"SELECT id FROM swims WHERE {eligible_result_sql()} ORDER BY id"
            ).fetchall()
        self.assertEqual(rows, [(1,), (2,), (3,), (6,)])

    @patch("swimresults.athletes.service.fetch_swimmer_summary_rows")
    def test_fetch_swimmer_summaries_filters_non_ready_and_age_group(self, mock_rows) -> None:
        mock_rows.return_value = [
            {
                "swimmer_id": 1,
                "name": "Alice",
                "swimmer_age": 15,
                "courses": "Y,L",
                "result_count": 2,
                "last_error": None,
            },
            {
                "swimmer_id": 2,
                "name": "Bob",
                "swimmer_age": 15,
                "courses": "Y",
                "result_count": 0,
                "last_error": "err",
            },
        ]

        results = fetch_swimmer_summaries(
            connection=None,  # mocked repository call ignores connection
            age_group="15-16",
            compute_status_fn=lambda *, result_count, last_error: "ready" if result_count > 0 and not last_error else "error",
            age_group_for_age_fn=lambda age: "15-16" if age == 15 else None,
        )

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["name"], "Alice")
        self.assertEqual(results[0]["courses"], ["L", "Y"])

    @patch("swimresults.athletes.service.fetch_swimmer_summary_rows")
    def test_fetch_swimmer_summaries_orders_by_last_name(self, mock_rows) -> None:
        mock_rows.return_value = [
            {"swimmer_id": 1, "name": "Amy Zebra", "swimmer_age": 15, "courses": "Y", "result_count": 1, "last_error": None},
            {"swimmer_id": 2, "name": "Zoe Adams", "swimmer_age": 15, "courses": "Y", "result_count": 1, "last_error": None},
            {"swimmer_id": 3, "name": "John Doe Jr.", "swimmer_age": 15, "courses": "Y", "result_count": 1, "last_error": None},
        ]

        results = fetch_swimmer_summaries(
            connection=None,
            compute_status_fn=lambda *, result_count, last_error: "ready",
        )

        self.assertEqual([row["name"] for row in results], ["Zoe Adams", "John Doe Jr.", "Amy Zebra"])



def test_fetch_swimmer_detail_returns_none_when_not_ready(populated):
    fixture, _, _ = populated
    with connect_results_db(fixture.db_path, club_slug="fmc") as connection:
        connection.execute("UPDATE swimmers SET last_error='err' WHERE swimmer_id=1")
        assert fetch_swimmer_detail(connection, 1, compute_status_fn=lambda **_: "error") is None


def test_fetch_swimmer_detail_applies_classification_fields(populated):
    fixture, _, _ = populated
    fixture._configure_roster(season_id=29, course_type="short", swimmer_ids=(1,))
    with connect_results_db(fixture.db_path, club_slug="fmc") as connection:
        connection.execute("UPDATE results SET swimmer_age=NULL WHERE swimmer_id=1")
        payload = fetch_swimmer_detail(
            connection, 1, roster_key="29:short",
            compute_status_fn=lambda **_: "ready",
            age_group_for_age_fn=lambda age: "15-16" if age == 15 else None,
            classify_standard_fn=lambda result, gender: {"standard_label": "AAA"},
            classify_illinois_qualifiers_fn=lambda result, gender: {"regional_qualified": True},
        )
        assert payload is not None
        assert payload["swimmer"]["status"] == "ready"
        assert payload["swimmer"]["age_group"] == "15-16"
        swim = next(row for row in payload["results"] if row["time_text"] == "52.10")
        assert swim["current_comparison"]["standard_label"] == "AAA"
        assert swim["current_comparison"]["regional_qualified"] is True
        assert swim["swimmer_age"] is None
        assert swim["standards_basis"]["age_group"] == "15-16"
        assert swim["standard_label"] == "AAA"
        assert swim["regional_qualified"] is False
        assert [(cut["meet_level"], cut["qualified"]) for cut in swim["senior_cuts"]] == [
            ("winter_senior_regional", True), ("winter_senior_champs", True),
        ]
        assert any(row["value"] == "29:short" for row in payload["available_season_options"])
        assert payload["available_meets"][0]["meet_id"] == 10


def test_individual_times_detail_work_does_not_grow_with_other_swimmers_meets(populated):
    fixture, _, _ = populated
    fixture._configure_roster(season_id=29, course_type="short", swimmer_ids=(1, 2))
    with connect_results_db(fixture.db_path, club_slug="fmc") as connection:
        def measure_detail():
            progress_calls = 0

            def progress():
                nonlocal progress_calls
                progress_calls += 1
                return 0

            connection.set_progress_handler(progress, 100)
            try:
                payload = fetch_swimmer_detail(connection, 1, roster_key="29:short")
            finally:
                connection.set_progress_handler(None, 0)
            return payload, progress_calls

        fetch_swimmer_detail(connection, 1, roster_key="29:short")
        before, before_work = measure_detail()
        assert before and before["results"] and before["available_meets"]
        connection.executemany(
            "INSERT INTO swimmer_meets VALUES (2, ?, 'Other meets', '2026-01-01', '', 'fixture')",
            ((meet_id,) for meet_id in range(1000, 1500)),
        )
        connection.commit()

        after, after_work = measure_detail()
        assert after == before
        assert after_work <= before_work + 5
