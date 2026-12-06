from __future__ import annotations

import unittest

from swimresults.shared.standard_tables import AchievementAppearance
from unittest.mock import patch

from swimresults.results.standards.service import classify_illinois_qualifiers, classify_standard, spreadsheet_cell_payload, spreadsheet_columns


class StandardsServiceTests(unittest.TestCase):
    @patch("swimresults.results.standards.service.load_national_standards")
    def test_classify_standard_uses_national_fallback(self, mock_national) -> None:
        mock_national.return_value = {
            ("15-16", "Female", "100 FR", "SCY"): [
                {"label": "AAA", "appearance": AchievementAppearance.for_label("AAA").as_dict(), "time": "52.99", "seconds": 52.99},
                {"label": "AA", "appearance": AchievementAppearance.for_label("AA").as_dict(), "time": "53.99", "seconds": 53.99},
            ]
        }
        result = classify_standard(
            {
                "swimmer_age": 15,
                "event_distance": 100,
                "event_stroke": "1",
                "event_course": "Y",
                "time_seconds": 52.10,
            },
            "F",
        )
        self.assertEqual(result["standard_label"], "AAA")
        self.assertEqual(result["standard_profile"], "usa_motivational")

    @patch("swimresults.results.standards.service.load_national_standards")
    def test_classify_standard_prefers_current_swimmer_age(self, mock_national) -> None:
        mock_national.return_value = {
            ("10 & under", "Male", "100 FL", "SCY"): [
                {"label": "AAAA", "appearance": AchievementAppearance.for_label("AAAA").as_dict(), "time": "1:09.99", "seconds": 69.99},
            ],
            ("17-18", "Male", "100 FL", "SCY"): [
                {"label": "AAAA", "appearance": AchievementAppearance.for_label("AAAA").as_dict(), "time": "49.99", "seconds": 49.99},
                {"label": "AAA", "appearance": AchievementAppearance.for_label("AAA").as_dict(), "time": "52.49", "seconds": 52.49},
                {"label": "AA", "appearance": AchievementAppearance.for_label("AA").as_dict(), "time": "54.99", "seconds": 54.99},
            ],
        }

        result = classify_standard(
            {
                "swimmer_age": 7,
                "current_swimmer_age": 17,
                "event_distance": 100,
                "event_stroke": "4",
                "event_course": "Y",
                "time_seconds": 53.11,
            },
            "M",
        )

        self.assertEqual(result["age_group"], "17-18")
        self.assertEqual(result["standard_label"], "AA")
        self.assertEqual(result["standard_class"], "standard-aa")

    def test_next_standard_uses_same_tie_order_as_award(self) -> None:
        appearance = AchievementAppearance.for_label("A").as_dict()
        cuts = [
            {"label": label, "seconds": seconds, "appearance": appearance}
            for label, seconds in (("Faster", 29.0), ("Alpha", 30.0), ("Beta", 30.0))
        ]
        swim = {"competition_age": 12, "event_distance": 50, "event_stroke": "1", "event_course": "Y"}
        before_cut = classify_standard(
            {**swim, "time_seconds": 31.0}, "F", candidates=cuts, include_comparison_cuts=True,
        )
        at_cut = classify_standard(
            {**swim, "time_seconds": 30.0}, "F", candidates=cuts, include_comparison_cuts=True,
        )

        self.assertEqual(before_cut["next_standard"], {"label": "Alpha", "seconds": 30.0})
        self.assertEqual(at_cut["standard_label"], "Alpha")
        self.assertEqual(at_cut["next_standard"], {"label": "Faster", "seconds": 29.0})

    @patch("swimresults.results.standards.service.load_illinois_standards")
    def test_illinois_qualifiers_use_current_senior_age(self, mock_illinois) -> None:
        mock_illinois.return_value = {
            ("15-18", "Female", "100 FR", "SCY", "winter_senior_regional"): {
                "time": "59.09", "label": "Regionals",
                "appearance": AchievementAppearance.for_label("Regionals").as_dict(),
                "seconds": 59.09,
            },
            ("15-18", "Female", "100 FR", "SCY", "winter_senior_champs"): {
                "time": "53.39", "label": "Championships",
                "appearance": AchievementAppearance.for_label("Championships").as_dict(),
                "seconds": 53.39,
            },
        }

        result = classify_illinois_qualifiers(
            {
                "swimmer_age": 13,
                "current_swimmer_age": 15,
                "event_distance": 100,
                "event_stroke": "1",
                "event_course": "Y",
                "time_seconds": 55.50,
            },
            "F",
        )

        self.assertEqual(result["illinois_age_label"], "15-18")
        self.assertIsNone(result["regional_cut"])
        self.assertIsNone(result["age_group_cut"])
        self.assertFalse(result["regional_qualified"])
        self.assertFalse(result["age_group_qualified"])
        self.assertEqual(
            [(row["meet_level"], row["qualified"]) for row in result["senior_cuts"]],
            [("winter_senior_regional", True), ("winter_senior_champs", False)],
        )

    @patch("swimresults.results.standards.service.load_national_standards")
    @patch("swimresults.results.standards.service.load_illinois_standards")
    def test_spreadsheet_standards_prefer_group_age(self, mock_illinois, mock_national) -> None:
        mock_illinois.return_value = {}
        mock_national.return_value = {
            ("10 & under", "Male", "100 FL", "SCY"): [
                {"label": "AAAA", "appearance": AchievementAppearance.for_label("AAAA").as_dict(), "time": "1:09.99", "seconds": 69.99},
            ],
            ("17-18", "Male", "100 FL", "SCY"): [
                {"label": "AA", "appearance": AchievementAppearance.for_label("AA").as_dict(), "time": "54.99", "seconds": 54.99},
            ],
        }

        payload = spreadsheet_cell_payload(
            {
                "group_age": 10,
                "current_swimmer_age": 17,
                "swimmer_age": 7,
                "event_distance": 100,
                "event_stroke": "4",
                "event_course": "Y",
                "time_text": "53.11",
                "time_seconds": 53.11,
            },
            "M",
        )

        self.assertEqual(payload["standard_label"], "AAAA")
        self.assertEqual(payload["standards_basis"], {"kind": "current_comparison"})
        self.assertEqual(payload["standard_class"], "standard-aaaa")
        self.assertEqual(payload["standard_seconds"], 69.99)
        self.assertIsNone(payload["next_standard"])

    @patch("swimresults.results.standards.service.load_national_standards")
    @patch("swimresults.results.standards.service.load_illinois_standards")
    def test_championship_meet_keeps_national_standard_for_current_senior(self, mock_illinois, mock_national) -> None:
        mock_illinois.return_value = {
            ("13", "Female", "100 FR", "SCY", "age_group_champs"): {"time": "0:56.09", "seconds": 56.09},
        }
        mock_national.return_value = {}

        result = classify_standard(
            {
                "swimmer_age": 13,
                "current_swimmer_age": 15,
                "event_distance": 100,
                "event_stroke": "1",
                "event_course": "Y",
                "time_seconds": 55.50,
            },
            "F",
        )

        self.assertIsNone(result["standard_label"])
        self.assertEqual(result["standard_class"], "standard-none")
        self.assertEqual(result["standard_profile"], "usa_motivational")

    @patch("swimresults.results.standards.service.classify_illinois_qualifiers")
    def test_spreadsheet_cell_payload_includes_qualifiers(self, mock_qualifiers) -> None:
        mock_qualifiers.return_value = {
            "illinois_age_label": "13",
            "regional_cut": "1:01.19",
            "regional_qualified": True,
            "age_group_cut": "0:56.09",
            "age_group_qualified": False,
            "senior_cuts": [],
        }
        payload = spreadsheet_cell_payload({"time_text": "55.50", "time_seconds": 55.50}, "F")
        self.assertEqual(payload["time_text"], "55.50")
        self.assertEqual(payload["illinois_age_label"], "13")
        self.assertEqual(payload["regional_cut"], "1:01.19")
        self.assertTrue(payload["regional_qualified"])
        self.assertEqual(payload["age_group_cut"], "0:56.09")
        self.assertFalse(payload["age_group_qualified"])
        self.assertEqual(payload["senior_cuts"], [])

    def test_spreadsheet_columns_requires_valid_filters(self) -> None:
        self.assertEqual(spreadsheet_columns("", "F"), [])
        self.assertEqual(spreadsheet_columns("15-16", ""), [])


if __name__ == "__main__":
    unittest.main()
