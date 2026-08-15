from __future__ import annotations

import sqlite3
import unittest
from io import BytesIO

from openpyxl import load_workbook

from exports.service import render_current_view_csv, render_meet_entries_csv, render_meet_entries_xlsx, render_xlsx_export
from spreadsheet.builder import build_athletes_payload, filter_meets_for_age_groups, filter_meets_for_ages
from spreadsheet.service import build_spreadsheet_payload


class SpreadsheetServiceTests(unittest.TestCase):
    def test_meets_use_event_eligibility_with_participation_fallback(self) -> None:
        athletes = [
            {
                "name": "Amy Zimmerman",
                "meets": [
                    {
                        "meet_key": "result:1",
                        "meet_name": "11-12 Meet",
                        "participated": False,
                        "eligible_event_ages": ["11-12"],
                    },
                    {
                        "meet_key": "result:2",
                        "meet_name": "13-14 Meet",
                        "participated": True,
                        "eligible_event_ages": ["13-14"],
                    },
                    {"meet_key": "planned:3", "meet_name": "Legacy attended", "participated": True},
                    {"meet_key": "planned:4", "meet_name": "Legacy skipped", "participated": False},
                ],
            },
            {
                "name": "Zoe Adams",
                "meets": [
                    {
                        "meet_key": "result:1",
                        "meet_name": "11-12 Meet",
                        "participated": False,
                        "eligible_event_ages": ["11-12"],
                    },
                    {
                        "meet_key": "result:2",
                        "meet_name": "13-14 Meet",
                        "participated": False,
                        "eligible_event_ages": ["13-14"],
                    },
                    {"meet_key": "planned:3", "meet_name": "Legacy attended", "participated": False},
                    {"meet_key": "planned:4", "meet_name": "Legacy skipped", "participated": False},
                ],
            },
        ]

        filtered_group = filter_meets_for_age_groups(athletes, ("11",))
        filtered_age = filter_meets_for_ages(athletes, (13,))

        self.assertEqual(
            [[meet["meet_name"] for meet in athlete["meets"]] for athlete in filtered_group],
            [["11-12 Meet", "Legacy attended"], ["11-12 Meet", "Legacy attended"]],
        )
        self.assertEqual(
            [[meet["meet_name"] for meet in athlete["meets"]] for athlete in filtered_age],
            [["13-14 Meet", "Legacy attended"], ["13-14 Meet", "Legacy attended"]],
        )

    def test_build_spreadsheet_payload_returns_empty_without_required_filters(self) -> None:
        connection = sqlite3.connect(":memory:")
        try:
            payload = build_spreadsheet_payload(
                connection,
                season_id="",
                gender="",
                age_group="",
            )
        finally:
            connection.close()

        self.assertEqual(payload["athletes"], [])
        self.assertEqual(payload["top_cut_rows"], [])

    def test_spreadsheet_and_exports_sort_swimmers_by_last_name(self) -> None:
        swimmers = [
            {"swimmer_id": 1, "name": "Amy Zimmerman", "current_swimmer_age": 12},
            {"swimmer_id": 2, "name": "Zoe Adams", "current_swimmer_age": 12},
            {"swimmer_id": 3, "name": "Ben Carter Jr.", "current_swimmer_age": 12},
        ]
        athletes = build_athletes_payload(
            result_rows=[],
            previous_best_rows=[],
            roster_rows=swimmers,
            planned_meets=[{"planned_meet_id": 1, "meet_name": "Invite", "meet_date": "2026-09-01"}],
            planned_entries=[],
            columns=["50 FR"],
            gender="F",
            age_group_for_age_fn=lambda _age: "11-12",
            standards_event_name_fn=lambda _row: None,
            spreadsheet_cell_payload_fn=lambda _row, _gender: {},
        )
        expected_names = ["Zoe Adams", "Ben Carter Jr.", "Amy Zimmerman"]
        self.assertEqual([row["name"] for row in athletes], expected_names)

        payload = {
            "filters": {"season_label": "2025-26", "gender": "F", "age_group": "11-12", "course": "SCY"},
            "columns": ["50 FR"],
            "standard_rows": [],
            "top_cut_rows": [],
            "athletes": list(reversed(athletes)),
        }
        csv_lines = render_current_view_csv(payload).decode("utf-8-sig").splitlines()
        self.assertEqual(
            [line.split(",", 1)[0] for line in csv_lines[2:] if line.split(",", 1)[0]],
            expected_names,
        )

        meet_payload = {
            "meet": {"name": "Invite", "start_date": "2026-09-01"},
            "events": [],
            "entries": [],
            "swimmers": list(reversed(swimmers)),
        }
        meet_csv_lines = render_meet_entries_csv(meet_payload).decode("utf-8-sig").splitlines()
        self.assertEqual([line.split(",", 1)[0] for line in meet_csv_lines[2:]], expected_names)
        meet_workbook = load_workbook(BytesIO(render_meet_entries_xlsx(meet_payload)))
        self.assertEqual(
            [meet_workbook.active.cell(row, 1).value for row in range(2, 5)],
            expected_names,
        )

        sheet = {
            "title": "Girls 12",
            "columns": ["50 FR"],
            "standard_rows": [],
            "cut_rows": [],
            "athletes": list(reversed(athletes)),
        }
        workbook = load_workbook(BytesIO(render_xlsx_export([sheet])))
        athlete_names = [cell.value for cell in workbook["Girls 12"]["A"] if cell.value in expected_names]
        self.assertEqual(athlete_names, expected_names)


if __name__ == "__main__":
    unittest.main()
