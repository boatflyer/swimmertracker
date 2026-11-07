from __future__ import annotations
from swimresults.shared.ages import SeasonAgeAssignment
from swimresults.shared.season import CourseSeason

import unittest
from unittest.mock import patch

from swimresults.athletes.service import fetch_swimmer_detail, fetch_swimmer_summaries


class SwimmerServiceTests(unittest.TestCase):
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

    @patch("swimresults.athletes.service.fetch_swimmer_detail_swimmer_row")
    @patch("swimresults.athletes.service.fetch_swimmer_detail_results")
    @patch("swimresults.athletes.service.fetch_swimmer_result_seasons")
    @patch("swimresults.athletes.service.fetch_swimmer_result_meets")
    def test_fetch_swimmer_detail_returns_none_when_not_ready(
        self,
        mock_meets,
        mock_seasons,
        mock_results,
        mock_swimmer,
    ) -> None:
        mock_swimmer.return_value = {
            "swimmer_id": 1,
            "name": "Alice",
            "gender": "F",
            "swimmer_age": 15,
            "result_count": 0,
            "last_error": "err",
        }
        mock_results.return_value = []
        mock_seasons.return_value = []
        mock_meets.return_value = []

        payload = fetch_swimmer_detail(
            connection=None,
            swimmer_id=1,
            compute_status_fn=lambda *, result_count, last_error: "error",
            age_group_for_age_fn=lambda age: "15-16" if age == 15 else None,
            classify_standard_fn=lambda result, gender: {},
            classify_illinois_qualifiers_fn=lambda result, gender: {},
        )

        self.assertIsNone(payload)

    @patch("swimresults.athletes.service.fetch_swimmer_detail_swimmer_row")
    @patch("swimresults.athletes.service.fetch_swimmer_detail_results")
    @patch("swimresults.athletes.service.fetch_swimmer_result_seasons")
    @patch("swimresults.athletes.service.fetch_swimmer_result_meets")
    def test_fetch_swimmer_detail_applies_classification_fields(
        self,
        mock_meets,
        mock_seasons,
        mock_results,
        mock_swimmer,
    ) -> None:
        mock_swimmer.return_value = {
            "swimmer_id": 1,
            "name": "Alice",
            "gender": "F",
            "swimmer_age": 15,
            "_season_assignment": SeasonAgeAssignment.resolve(CourseSeason(29, "short"), None, 15).to_json(),
            "result_count": 1,
            "last_error": None,
        }
        mock_results.return_value = [{"event_name": "100 Y Free", "time_seconds": 52.1}]
        mock_seasons.return_value = [{"season_id": 29, "course_type": "short"}]
        mock_meets.return_value = [{"meet_id": 10, "name": "Test Meet", "start_date": "2026-01-01"}]

        payload = fetch_swimmer_detail(
            connection=None,
            swimmer_id=1,
            compute_status_fn=lambda *, result_count, last_error: "ready",
            age_group_for_age_fn=lambda age: "15-16" if age == 15 else None,
            classify_standard_fn=lambda result, gender: {"standard_label": "AAA"},
            classify_illinois_qualifiers_fn=lambda result, gender: {"regional_qualified": True},
        )

        assert payload is not None
        self.assertEqual(payload["swimmer"]["status"], "ready")
        self.assertEqual(payload["swimmer"]["age_group"], "15-16")
        self.assertEqual(payload["results"][0]["current_comparison"]["standard_label"], "AAA")
        self.assertTrue(payload["results"][0]["current_comparison"]["regional_qualified"])
        self.assertIsNone(payload["results"][0]["standard_label"])
        self.assertFalse(payload["results"][0]["regional_qualified"])
        self.assertEqual(payload["available_season_options"][0]["value"], "29:short")
        self.assertEqual(payload["available_meets"][0]["meet_id"], 10)


if __name__ == "__main__":
    unittest.main()
