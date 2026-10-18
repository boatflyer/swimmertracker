from __future__ import annotations

from tests._query_helpers import response_data

from io import BytesIO
import os
import sqlite3
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from swimresults.imports.repository import upsert_identity_profile
from tests._test_data import MeetReference, SwimResult, Swimmer, connect_test_db, init_db, replace_swimmer_results, upsert_swimmers
from werkzeug.security import generate_password_hash

os.environ.setdefault("SWIMRESULTS_LOCAL_DEV", "1")

from swimresults.access.repository import parent_group_swimmer_names
from swimresults.platform.database import connect_results_db
from swimresults.results.exports.service import build_export_sheets, render_current_view_csv, render_xlsx_export
from swimresults.results.groups.service import build_spreadsheet_payload
from tests._test_auth_helpers import insert_coach_account
from swimresults.runtime.factory import create_app


class ChampionshipAgeIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "championship.sqlite"
        self.hy3_db_path = self.db_path
        connection = connect_test_db(self.db_path)
        init_db(connection)
        swimmers = [
            Swimmer(1, "Alice Example", "F", "Downers Grove, IL", 1, "https://example.test/roster", "https://example.test/1"),
            Swimmer(2, "Gap Example", "F", "Downers Grove, IL", 1, "https://example.test/roster", "https://example.test/2"),
            Swimmer(3, "Fallback Example", "F", "Downers Grove, IL", 1, "https://example.test/roster", "https://example.test/3"),
        ]
        upsert_swimmers(connection, swimmers, synced_at="2026-04-01T00:00:00+00:00")
        connection.close()
        bootstrap = connect_results_db(self.db_path)
        bootstrap.close()
        connection = connect_test_db(self.db_path)
        upsert_identity_profile(
            connection,
            1,
            first_name="Alice",
            last_name="Example",
            preferred_name="",
            birth_date="2015-03-08",
            updated_at="2026-04-01T00:00:00+00:00",
        )
        upsert_identity_profile(
            connection,
            2,
            first_name="Gap",
            last_name="Example",
            preferred_name="",
            birth_date="2011-03-06",
            updated_at="2026-04-01T00:00:00+00:00",
        )
        for swimmer_id, swimmer_age, time_seconds in ((1, 10, 61.1), (2, 15, 62.2), (3, 15, 63.3)):
            replace_swimmer_results(
                connection,
                swimmer_id=swimmer_id,
                swimmer_age=swimmer_age,
                meets=[
                    MeetReference(
                        swimmer_id=swimmer_id,
                        meet_id=swimmer_id,
                        meet_name="Spring Invite",
                        meet_date="2026-03-18",
                        meet_url="https://example.test/meet",
                        source_url="https://example.test/results",
                    )
                ],
                results=[
                    SwimResult(
                        swimmer_id=swimmer_id,
                        meet_id=swimmer_id,
                        meet_name="Spring Invite",
                        meet_date="2026-03-18",
                        season_id=29,
                        swimmer_age=swimmer_age,
                        event_age="10-18",
                        event_id=f"{swimmer_id}|100|Y|1",
                        event_name="100 Y Free",
                        event_course="Y",
                        event_distance=100,
                        event_stroke="1",
                        num_legs=1,
                        round_name="Finals",
                        time_text=f"{time_seconds:.2f}",
                        time_seconds=time_seconds,
                        place_text="1",
                        improvement_text=None,
                        flags="PB",
                        result_url=f"https://example.test/results/{swimmer_id}",
                        source_url="https://example.test/results",
                    )
                ],
                synced_at="2026-04-01T00:00:00+00:00",
            )
        from swimresults.athletes.rosters.repository import create_or_update_season_roster, upsert_roster_member
        from swimresults.shared.season import current_course_season
        from datetime import date
        current = current_course_season(date.today())
        connection.row_factory = sqlite3.Row
        roster_id = create_or_update_season_roster(connection, season_id=current.season_id,
            course_type=current.course_type, timestamp="2026-10-17", actor="test")
        for swimmer_id, fallback in ((1, 10), (2, 15), (3, 15)):
            upsert_roster_member(connection, team_roster_id=roster_id, swimmer_id=swimmer_id,
                eligibility_age=fallback, timestamp="2026-10-17", actor="test")
        connection.commit()
        connection.close()

        self.app = create_app(self.db_path)
        self.client = self.app.test_client()
        insert_coach_account(
            self.db_path,
            email="coach@example.com",
            password_hash=generate_password_hash("1234"),
            club_slug="fmc",
        )
        self._coach_login()

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def _coach_login(self) -> None:
        login_page = self.client.get("/login")
        csrf_token = login_page.data.decode("utf-8").split('name="csrf_token" value="', 1)[1].split('"', 1)[0]
        response = self.client.post(
            "/login",
            data={"csrf_token": csrf_token, "email": "coach@example.com", "password": "1234"},
            follow_redirects=False,
        )
        self.assertEqual(response.status_code, 302)

    def _assert_no_dob(self, value: object) -> None:
        if isinstance(value, dict):
            self.assertNotIn("birth_date", value)
            self.assertNotIn("dob", value)
            for nested in value.values():
                self._assert_no_dob(nested)
        elif isinstance(value, list):
            for nested in value:
                self._assert_no_dob(nested)

    def test_results_spreadsheet_relay_and_analysis_share_championship_membership(self) -> None:
        results = response_data(self.client.get("/club/fmc/api/v1/athletes?gender=F&age_group=12"))
        self.assertEqual([row["name"] for row in results["swimmers"]], ["Alice Example"])
        self.assertEqual(results["swimmers"][0]["current_groups"], ["12"])
        self._assert_no_dob(results)

        detail = response_data(self.client.get("/club/fmc/api/v1/athletes/1?age_group=12"))
        self.assertEqual(detail["swimmer"]["group_basis_kind"], "predicted")
        self.assertEqual(detail["swimmer"]["current_groups"], ["12"])
        self._assert_no_dob(detail)

        spreadsheet = response_data(self.client.get(
            "/club/fmc/api/v1/reports/group-times?season_id=29&gender=F&age_group=11&course=Y"
        ))
        self.assertEqual([row["name"] for row in spreadsheet["athletes"]], ["Alice Example"])
        self.assertEqual(spreadsheet["athletes"][0]["group_age"], 11)
        self._assert_no_dob(spreadsheet)

        from datetime import date
        from swimresults.shared.season import dashboard_season_id_for_date, course_type_for_date
        from swimresults.athletes.rosters.repository import create_or_update_season_roster, upsert_roster_member
        connection = connect_results_db(self.db_path, club_slug="fmc")
        roster_id = create_or_update_season_roster(connection, season_id=dashboard_season_id_for_date(date.today()),
            course_type=course_type_for_date(date.today()), timestamp="2026-09-07", actor="test")
        for swimmer_id in (1, 2, 3):
            upsert_roster_member(connection, team_roster_id=roster_id, swimmer_id=swimmer_id, timestamp="2026-09-07", actor="test")
        connection.commit()
        connection.close()
        relay = response_data(self.client.get(
            "/club/fmc/api/v1/reports/relays?course=Y&gender=F&age_group=12&relay_type=400_free"
        ))
        self.assertEqual([row["name"] for row in relay["available_swimmers"]], ["Alice Example"])
        self._assert_no_dob(relay)

        analysis = response_data(self.client.get(
            "/club/fmc/api/v1/athletes/1?include=history,standards&event_name=100%20Y%20Free&course=Y&age_group=12"
        ))["history"]
        self.assertEqual(analysis["swimmer"]["age_group"], "11-12")
        self.assertEqual(analysis["swimmer"]["current_groups"], ["12"])
        self._assert_no_dob(analysis)

    def test_export_tabs_and_parent_preview_use_the_same_selected_age(self) -> None:
        connection = connect_test_db(self.db_path)
        connection.row_factory = sqlite3.Row
        sheets = build_export_sheets(connection, season_id=29, course_code="Y")
        names_by_title = {
            sheet["title"]: [athlete["name"] for athlete in sheet["athletes"]]
            for sheet in sheets
        }
        self.assertIn("Alice Example", names_by_title["Girls 10"])
        self.assertIn("Alice Example", names_by_title["Girls 11"])
        self.assertNotIn("Gap Example", names_by_title.get("Girls 15", []))
        self.assertIn("Fallback Example", names_by_title["Girls 15"])
        self.assertEqual(
            parent_group_swimmer_names(connection, season_id=29, gender="F", age_group="11"),
            ["Alice Example"],
        )
        connection.close()

    def test_group_basis_text_is_not_written_to_spreadsheet_exports(self) -> None:
        connection = connect_test_db(self.db_path)
        connection.row_factory = sqlite3.Row
        payload = build_spreadsheet_payload(
            connection,
            season_id="29",
            gender="F",
            age_group="11",
            course="Y",
        )
        csv_bytes = render_current_view_csv(payload)
        self.assertNotIn(b"Age at", csv_bytes)
        self.assertNotIn(b"Imported age", csv_bytes)

        multi_group_payload = build_spreadsheet_payload(
            connection,
            season_id="29",
            gender="F",
            age_groups=("11", "12"),
            course="Y",
        )
        self.assertTrue(all(" · " not in str(row["label"]) for row in multi_group_payload["standard_rows"]))
        self.assertNotIn(" · ".encode(), render_current_view_csv(multi_group_payload))

        export_sheets = build_export_sheets(connection, season_id=29, course_code="Y")
        self.assertTrue(all("group_basis_date" not in sheet for sheet in export_sheets))
        self.assertTrue(all("group_basis_kind" not in sheet for sheet in export_sheets))
        self.assertTrue(all("group_basis_source" not in sheet for sheet in export_sheets))
        xlsx_bytes = render_xlsx_export(export_sheets)
        with ZipFile(BytesIO(xlsx_bytes)) as archive:
            workbook_text = b"".join(archive.read(name) for name in archive.namelist())
        self.assertNotIn(b"Age at", workbook_text)
        self.assertNotIn(b"Imported age", workbook_text)
        connection.close()

    def test_multi_group_standards_are_stable_and_labeled(self) -> None:
        connection = connect_test_db(self.db_path)
        connection.row_factory = sqlite3.Row
        younger_first = build_spreadsheet_payload(
            connection,
            season_id="29",
            gender="F",
            age_groups=("10", "11"),
            course="Y",
        )
        older_first = build_spreadsheet_payload(
            connection,
            season_id="29",
            gender="F",
            age_groups=("11", "10"),
            course="Y",
        )
        connection.close()

        younger_athlete = next(row for row in younger_first["athletes"] if row["name"] == "Alice Example")
        older_athlete = next(row for row in older_first["athletes"] if row["name"] == "Alice Example")
        self.assertEqual(younger_athlete["current_swimmer_age"], 11)
        self.assertEqual(younger_athlete["age_group"], "11-12")
        self.assertEqual(younger_athlete["previous_best"], older_athlete["previous_best"])
        self.assertEqual(younger_athlete["meets"], older_athlete["meets"])
        labels = [row["label"] for row in younger_first["standard_rows"]]
        self.assertEqual(len(labels), len(set(labels)))
        self.assertIn("B · 10 & under", labels)
        self.assertIn("B · 11-12", labels)


if __name__ == "__main__":
    unittest.main()
