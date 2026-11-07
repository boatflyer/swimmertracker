from __future__ import annotations

import sqlite3
import unittest
from dataclasses import replace
from datetime import timedelta
from io import BytesIO
from unittest.mock import patch

import pytest
from openpyxl import load_workbook

from swimresults.results.exports.service import render_current_view_csv, render_xlsx_export
from swimresults.meets.exports import render_meet_entries_csv, render_meet_entries_xlsx
from swimresults.results.groups.builder import build_athletes_payload, filter_meets_for_group_participation
from swimresults.results.groups import service
from swimresults.results.groups.options import season_options
from swimresults.results.groups.repository import fetch_spreadsheet_season_courses
from swimresults.results.groups.service import build_spreadsheet_payload
from swimresults.platform.database import connect_results_db
from swimresults.shared.season import CourseSeason
from tests.test_cleanup_workflows import populated


class SpreadsheetServiceTests(unittest.TestCase):
    def test_one_group_participant_makes_a_meet_visible_to_every_group_swimmer(self) -> None:
        athletes = [
            {
                "name": "Amy Zimmerman",
                "meets": [
                    {
                        "meet_key": "result:1",
                        "meet_name": "11-12 Meet",
                        "participated": False,
                    },
                    {
                        "meet_key": "result:2",
                        "meet_name": "13-14 Meet",
                        "participated": True,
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
                    },
                    {
                        "meet_key": "result:2",
                        "meet_name": "13-14 Meet",
                        "participated": False,
                    },
                    {"meet_key": "planned:3", "meet_name": "Legacy attended", "participated": False},
                    {"meet_key": "planned:4", "meet_name": "Legacy skipped", "participated": False},
                ],
            },
        ]

        filtered_group = filter_meets_for_group_participation(athletes)

        self.assertEqual(
            [[meet["meet_name"] for meet in athlete["meets"]] for athlete in filtered_group],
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


def test_one_authorized_load_can_project_multiple_groups_without_sql(populated):
    fixture, _, _ = populated
    fixture._configure_roster(season_id=29, course_type="short", swimmer_ids=(1, 2))
    with connect_results_db(fixture.db_path, club_slug="fmc") as connection:
        connection.execute("UPDATE swimmers SET swimmer_age=15,last_error=NULL WHERE swimmer_id=2")
        connection.execute("""INSERT INTO planned_meets(name,start_date,season_id,course,status,created_at,created_by,updated_at)
            VALUES ('Girls entry only','2026-03-19',29,'Y','scheduled','2026-01-01','test','2026-01-01')""")
        meet_id = connection.execute("SELECT planned_meet_id FROM planned_meets WHERE name='Girls entry only'").fetchone()[0]
        connection.execute("""INSERT INTO planned_meet_entries(planned_meet_id,swimmer_id,event_key,entry_status,updated_at,updated_by)
            VALUES (?,1,'100 FR','entered','2026-01-01','test')""", (meet_id,))
        from swimresults.athletes.profiles.ages.service import recalculate_season_assignment
        roster_id = connection.execute("SELECT team_roster_id FROM team_rosters WHERE season_id=29 AND course_type='short'").fetchone()[0]
        recalculate_season_assignment(connection, roster_id, 2, actor="test", reason="Establish the supplied male fixture evidence", legacy_age=15)
        union = service.normalize_group_times_selection(
            connection, season_id="29", age_group="15-16", course="Y",
        )
        girls = service.normalize_group_times_selection(
            connection, season_id="29", gender="F", age_group="15-16", course="Y",
        )
        boys = service.normalize_group_times_selection(
            connection, season_id="29", gender="M", age_group="15-16", course="Y",
        )
        expected_girls = build_spreadsheet_payload(connection, season_id="29", gender="F", age_group="15-16")
        expected_boys = build_spreadsheet_payload(connection, season_id="29", gender="M", age_group="15-16")
        names = ("fetch_spreadsheet_rows", "fetch_previous_best_rows", "fetch_spreadsheet_planned_meets", "fetch_spreadsheet_planned_entries")
        from contextlib import ExitStack
        with ExitStack() as stack:
            counters = [stack.enter_context(patch.object(service, name, wraps=getattr(service, name))) for name in names]
            with patch.object(service, "fetch_spreadsheet_roster_rows", side_effect=AssertionError("Roster already resolved")):
                data = service.load_group_times_data(connection, union)
            assert len(data.planned_meets) == len(data.planned_entries) == 1
            assert [counter.call_count for counter in counters] == [1, 1, 1, 1]
            statements = []
            connection.set_trace_callback(statements.append)
            try:
                assert service.project_group_times_payload(data, girls) == expected_girls
                assert service.project_group_times_payload(data, boys) == expected_boys
                assert service.project_group_times_payload(data, girls) == expected_girls
                with pytest.raises(ValueError, match="within the loaded selection"):
                    service.project_group_times_payload(data, replace(girls, swimmer_ids=(999,)))
                with pytest.raises(ValueError, match="loaded course season"):
                    service.project_group_times_payload(data, replace(girls, course_code="L"))
            finally:
                connection.set_trace_callback(None)
            assert statements == []
            assert [counter.call_count for counter in counters] == [1, 1, 1, 1]
        assert all("_birth_date" in row for row in data.roster_rows)
        assert all("group_age" not in row for row in data.rows)
        assert [row["swimmer_id"] for row in expected_boys["athletes"]] == [2]
        assert expected_boys["athletes"][0]["meets"] == []


def test_empty_selection_skips_history_and_future_state_is_rejected(populated):
    fixture, _, _ = populated
    fixture._configure_roster(season_id=29, course_type="short")
    with connect_results_db(fixture.db_path, club_slug="fmc") as connection:
        connection.execute("DELETE FROM team_roster_members WHERE team_roster_id IN (SELECT team_roster_id FROM team_rosters WHERE season_id=29 AND course_type='short')")
        selection = service.normalize_group_times_selection(connection, season_id="29", age_group="15-16")
        assert selection.swimmer_ids == ()
        statements = []
        connection.set_trace_callback(statements.append)
        data = service.load_group_times_data(connection, selection)
        payload = service.project_group_times_payload(data, selection)
        connection.set_trace_callback(None)
        assert statements == []
        assert payload["athletes"] == []
        with pytest.raises(ValueError, match="not available yet"):
            build_spreadsheet_payload(connection, season_id="999", age_group="15-16")


def test_result_only_options_verify_eligibility_calendar_and_legacy_scm_live(populated):
    fixture, _, _ = populated
    fixture._configure_roster(swimmer_ids=(1,))
    with connect_results_db(fixture.db_path, club_slug="fmc") as connection:
        connection.execute("""INSERT INTO results(swimmer_id,meet_id,season_id,swimmer_age,event_age,
            event_id,event_name,event_course,event_distance,event_stroke,num_legs,round_name,
            time_text,time_seconds,flags,source_url)
            SELECT swimmer_id,meet_id,27,swimmer_age,event_age,'legacy-scm','100 M Free','M',
                event_distance,event_stroke,num_legs,round_name,time_text,time_seconds,'DQ','legacy.hy3'
            FROM results WHERE swimmer_id=1 AND event_stroke='1'""")

        def pairs():
            return [(row["season_id"], row["course_code"]) for row in fetch_spreadsheet_season_courses(connection)]

        assert (27, "S") not in pairs()
        connection.execute("UPDATE results SET flags=NULL WHERE source_url='legacy.hy3'")
        assert pairs().count((27, "S")) == 1
        connection.execute("""INSERT INTO results(swimmer_id,meet_id,season_id,swimmer_age,event_age,
            event_id,event_name,event_course,event_distance,event_stroke,num_legs,round_name,
            time_text,time_seconds,source_url)
            SELECT swimmer_id,meet_id,season_id,swimmer_age,event_age,'modern-scm','100 S Free','S',
                event_distance,event_stroke,num_legs,round_name,time_text,time_seconds,'modern.hy3'
            FROM results WHERE source_url='legacy.hy3'""")
        assert pairs().count((27, "S")) == 1
        statements = []
        connection.set_trace_callback(statements.append)
        restricted = fetch_spreadsheet_season_courses(connection, allowed_season_id=27)
        connection.set_trace_callback(None)
        assert restricted == [{"season_id": 27, "course_code": "S"}]
        checks = [sql for sql in statements if sql.lstrip().startswith("SELECT 1 FROM results")]
        assert len(checks) == 1
        plan = [row[3] for row in connection.execute("EXPLAIN QUERY PLAN " + checks[0])]
        assert any("source_swimmer_lookup (club_id=? AND swimmer_id=?)" in node for node in plan)
        assert "MATERIALIZE swimmer_meets" not in plan
        options = season_options(connection, allowed_season_id=27)
        assert [row["id"] for row in options] == ["27:L", "27:Y", "27:S"]
        assert options[-1]["label"].endswith(" · SCM")
        connection.execute("UPDATE swimmer_meets SET meet_date='2026-04-01' WHERE meet_id=10")
        assert (27, "S") not in pairs()
        connection.execute("DELETE FROM swimmer_meets WHERE meet_id=10")
        assert (27, "S") in pairs()
        connection.execute("UPDATE swimmers SET last_error='unavailable' WHERE swimmer_id=1")
        assert (27, "S") not in pairs()
        connection.execute("UPDATE swimmers SET last_error=NULL WHERE swimmer_id=1")
        assert (27, "S") in pairs()
        connection.execute("DELETE FROM team_roster_members WHERE swimmer_id=1")
        assert (27, "S") not in pairs()


@pytest.mark.parametrize("course", ["short", "long"])
def test_saved_empty_rosters_obey_availability_boundaries(populated, course):
    fixture, _, _ = populated
    season = CourseSeason(31, course)
    fixture._configure_roster(season_id=31, course_type=course)
    with connect_results_db(fixture.db_path, club_slug="fmc") as connection:
        key = f"31:{'Y' if course == 'short' else 'L'}"
        boundary = season.roster_available_on
        for day, available in ((boundary - timedelta(days=1), False), (boundary, True), (boundary + timedelta(days=1), True)):
            keys = [row["id"] for row in season_options(connection, allowed_season_id=31, reference_date=day)]
            assert (key in keys) is available


def test_planned_only_options_follow_live_cancellation_and_calendar(populated):
    fixture, _, _ = populated
    with connect_results_db(fixture.db_path, club_slug="fmc") as connection:
        connection.execute("""INSERT INTO planned_meets(name,start_date,season_id,course,status,created_at,created_by,updated_at)
            VALUES ('Empty planned meet','2023-03-18',26,'S','scheduled','2023-01-01','test','2023-01-01')""")
        assert fetch_spreadsheet_season_courses(connection, allowed_season_id=26) == [{"season_id": 26, "course_code": "S"}]
        connection.execute("UPDATE planned_meets SET status='cancelled' WHERE season_id=26")
        assert fetch_spreadsheet_season_courses(connection, allowed_season_id=26) == []
        connection.execute("UPDATE planned_meets SET status='scheduled',start_date='2023-04-01' WHERE season_id=26")
        assert fetch_spreadsheet_season_courses(connection, allowed_season_id=26) == []
        connection.execute("UPDATE planned_meets SET course='L' WHERE season_id=26")
        assert fetch_spreadsheet_season_courses(connection, allowed_season_id=26) == [{"season_id": 26, "course_code": "L"}]


@pytest.mark.parametrize("history_policy", ["none", "existing"])
def test_group_times_transfer_uses_only_explicit_history_grants(populated, history_policy):
    from tests.test_shared_athletes import prepare_destination
    from swimresults.athletes.transfers.service import transfer_athlete

    fixture, _, _ = populated
    values = {**prepare_destination(fixture), "history_policy": history_policy}
    with connect_results_db(fixture.db_path, club_slug="fmc") as connection:
        transfer = transfer_athlete(connection, values, actor="test")
        connection.commit()
    with connect_results_db(fixture.db_path, club_slug="rise") as connection:
        payload = build_spreadsheet_payload(connection, season_id="30", gender="F", age_group="15-16")
        assert [row["swimmer_id"] for row in payload["athletes"]] == [transfer["swimmer_id"]]
        bests = payload["athletes"][0]["previous_best"]
        assert {event: cell["time_text"] for event, cell in bests.items()} == (
            {"100 FR": "52.10", "100 BK": "57.10"} if history_policy == "existing" else {}
        )
        pairs = fetch_spreadsheet_season_courses(connection, allowed_season_id=29)
        assert pairs == ([{"season_id": 29, "course_code": "Y"}] if history_policy == "existing" else [])


def test_previous_best_ties_keep_meet_round_order_and_actual_summer_date(populated):
    from swimresults.results.groups.repository import fetch_previous_best_rows

    fixture, _, _ = populated
    with connect_results_db(fixture.db_path, club_slug="fmc") as connection:
        for meet_id in (5, 7):
            connection.execute("""INSERT INTO swimmer_meets(swimmer_id,meet_id,meet_name,meet_date,meet_url,source_url)
                VALUES (1,?,'Summer yards tie','2026-06-01','','tie.hy3')""", (meet_id,))
        for meet_id, round_name in ((7, "FIN"), (5, "PRE"), (5, "FIN")):
            connection.execute("""INSERT INTO results(swimmer_id,meet_id,season_id,swimmer_age,event_age,event_id,
                event_name,event_course,event_distance,event_stroke,num_legs,round_name,time_text,time_seconds,source_url)
                SELECT swimmer_id,?,season_id,swimmer_age,event_age,event_id,event_name,event_course,event_distance,
                    event_stroke,num_legs,?,time_text,time_seconds,'tie.hy3'
                FROM results WHERE meet_id=10 AND swimmer_id=1 AND event_stroke='1'""", (meet_id, round_name))
        rows = fetch_previous_best_rows(connection, season_id=30, course_aliases=("Y",), swimmer_ids=(1,))
        winner = next(row for row in rows if row["event_stroke"] == "1")
        assert (winner["meet_id"], winner["round_name"], winner["time_seconds"], winner["meet_name"], winner["meet_date"]) == (
            5, "FIN", 52.10, "Summer yards tie", "2026-06-01",
        )


if __name__ == "__main__":
    unittest.main()
