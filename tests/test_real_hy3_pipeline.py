"""End-to-end tests that import a synthetic HY3 file and verify that the data
flowing through the API is *useful*, not just well-formed.

These tests are aimed at catching bugs that "200 OK" smoke tests miss —
e.g., the spreadsheet inspector pane failing to display the standard
that a swim achieved because the lookup keys don't line up.
"""

from __future__ import annotations

from tests._query_helpers import response_data
from tests.test_hy3_importer import build_b1_line, build_c1_line, build_d1_line, build_e1_line, build_e2_line

import os
import sqlite3
import unittest
from datetime import date, timedelta
from string import ascii_uppercase
from pathlib import Path
from tempfile import TemporaryDirectory

from werkzeug.security import generate_password_hash

os.environ.setdefault("SWIMRESULTS_LOCAL_DEV", "1")

from tests._test_auth_helpers import insert_coach_account
from tests._test_data import connect_test_db
from swimresults.runtime.factory import create_app

_TEST_COACH_PASSWORD = "1234"
_TEST_COACH_PASSWORD_HASH = generate_password_hash(_TEST_COACH_PASSWORD)


def _meet_fixture() -> bytes:
    today = date.today()
    stamp = today.strftime("%m%d%Y")
    records = [build_b1_line(name="Example Invitational", start_date=stamp, end_date=stamp), build_c1_line()]
    for index in range(1, 65):
        member = f"{index:05}"
        suffix = ascii_uppercase[(index - 1) // 26] + ascii_uppercase[(index - 1) % 26]
        birthday = (date(today.year - 15, 1, 1) + timedelta(days=index - 1)).strftime("%m%d%Y")
        records.append(build_d1_line(
            source_member_number=member, first_name=f"Swimmer{suffix}", last_name="Example",
            preferred_name="", usaswimming_id=f"A{index:013X}", dob=birthday, age="15",
        ))
        for distance, stroke, seconds in (
            (50, "A", 24.0), (100, "A", 53.0), (100, "B", 59.0),
            (100, "C", 65.0), (100, "D", 58.0),
        ):
            records.append(build_e1_line(member_number=member, distance=distance, stroke=stroke, low_age=0, high_age=109))
            records.append(build_e2_line(course="Y", time_seconds=seconds))
    return ("\n".join(records) + "\n").encode("ascii")


class RealHy3PipelineTests(unittest.TestCase):
    """Import a representative HY3 meet, then verify the API serves usable data."""

    def setUp(self) -> None:
        self.tmpdir = TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "real.sqlite"
        connect_test_db(self.db_path).close()
        self.app = create_app(self.db_path)
        self.client = self.app.test_client()
        insert_coach_account(
            self.db_path,
            email="example@example.com",
            password_hash=_TEST_COACH_PASSWORD_HASH,
            club_slug="fmc",
            is_active=1,
        )
        self._coach_login()
        self._import_real_hy3()

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    # -- helpers --------------------------------------------------------

    def _csrf_token(self, path: str) -> str:
        response = self.client.get(path)
        self.assertEqual(response.status_code, 200)
        html = response.data.decode("utf-8")
        marker = 'name="csrf_token" value="'
        self.assertIn(marker, html)
        return html.split(marker, 1)[1].split('"', 1)[0]

    def _coach_login(self) -> None:
        token = self._csrf_token("/login")
        response = self.client.post(
            "/login",
            data={"csrf_token": token, "email": "example@example.com", "password": "1234"},
            follow_redirects=False,
        )
        self.assertEqual(response.status_code, 302)

    def _import_real_hy3(self) -> None:
        from tests.test_submission_api import upload, headers, BASE
        from tests._submission_helpers import drain
        response = upload(self.client, _meet_fixture())
        self.assertEqual(response.status_code, 202, response.data)
        job_id = response.json['data']['submissions'][0]['id']
        drain(self.client)
        review = self.client.get(f'{BASE}/{job_id}/review')
        response = self.client.post(f'{BASE}/{job_id}/confirm',json={},headers=headers(self.client,**{'If-Match':review.headers['ETag']}))
        self.assertEqual(response.status_code,202,response.data)
        drain(self.client)
        connection = connect_test_db(self.db_path)
        row = connection.execute("SELECT status,swimmer_rows,results_written FROM import_runs ORDER BY import_run_id DESC LIMIT 1").fetchone()
        connection.close()
        self.assertEqual(row[0], 'completed')
        self.assertEqual(row[1], 64)
        self.assertEqual(row[2], 320)

    def _spreadsheet(self, season_id: int, gender: str, age_group: str, course: str = "Y") -> dict:
        response = self.client.get(
            "/club/fmc/api/v1/reports/group-times",
            query_string={"season_id": season_id, "gender": gender, "age_group": age_group, "course": course}
        )
        self.assertEqual(response.status_code, 200)
        return response_data(response)

    def _find_populated_spreadsheet(self) -> tuple[int, str, str, dict]:
        opts = response_data(self.client.get("/club/fmc/api/v1/reports/group-times/options"))
        for season in opts["seasons"]:
            for gender in ("F", "M"):
                for age_group in ("15-16", "13-14", "11-12", "17-18", "10 & under"):
                    payload = self._spreadsheet(season["season_id"], gender, age_group, season["course"])
                    if any(
                        cell and cell.get("time_seconds") not in (None, 0)
                        for athlete in payload["athletes"]
                        for _, cell in self._athlete_result_cells(athlete)
                    ):
                        return season["season_id"], gender, age_group, payload
        self.fail("No spreadsheet group with a timed result cell found from imported HY3 data.")

    @staticmethod
    def _athlete_result_cells(athlete: dict):
        for meet in athlete["meets"]:
            yield from meet["cells"].items()

    # -- bug 1: cells expose enough data for the inspector to render ---

    def test_spreadsheet_cells_have_time_text_and_seconds(self) -> None:
        """Every cell shown to a coach must carry both display + numeric time;
        the inspector and the cell color depend on `time_seconds > 0`."""
        season_id, gender, age_group, payload = self._find_populated_spreadsheet()

        problems = []
        for athlete in payload["athletes"]:
            for meet in athlete["meets"]:
                for event, cell in meet["cells"].items():
                    if not cell:
                        continue
                    if not cell.get("time_text") or cell.get("time_seconds") in (None, 0):
                        problems.append(
                            f"meet {meet['meet_name']!r} {athlete['name']!r} "
                            f"{event!r} -> {cell!r}"
                        )
        self.assertEqual(
            problems,
            [],
            f"{len(problems)} cells are missing time_text or time_seconds. "
            f"First few: {problems[:5]}",
        )

    # -- bug 2: inspector standard lookup keys must align with API ------

    def test_inspector_lookup_key_matches_national_standards(self) -> None:
        """`sheet.js` `classifyCell` builds the lookup key as
        `[athlete.age_group, "Female|Male", column_event_name, "SCY"]`.
        That tuple must exist in `/api/v1/standards`, otherwise the
        inspector silently shows "No standard achieved" for every swim.
        """
        season_id, gender, age_group, payload = self._find_populated_spreadsheet()

        standards_payload = response_data(self.client.get("/club/fmc/api/v1/standards"))
        standards_keys = {
            (
                row["age_group"],
                row["gender"],
                row["event"],
                row["course"],
            )
            for row in standards_payload["standards"]
        }

        gender_label = {"F": "Female", "M": "Male"}[gender]
        unmatched = []
        checked = []
        for athlete in payload["athletes"]:
            athlete_age_group = athlete.get("age_group") or age_group
            for event, cell in self._athlete_result_cells(athlete):
                if not cell or not cell.get("time_seconds"):
                    continue
                key = (athlete_age_group, gender_label, event, "SCY")
                checked.append(key)
                if key not in standards_keys:
                    unmatched.append(key)

        self.assertGreater(len(checked), 0, "No timed spreadsheet cells were available for inspector lookup validation.")
        self.assertEqual(
            unmatched,
            [],
            f"Inspector lookup keys missing from /api/v1/standards. "
            f"This means the inspector pane will display 'No standard achieved' "
            f"for these events. First few: {unmatched[:5]}",
        )

    def test_inspector_resolves_a_real_standard_for_known_swim(self) -> None:
        """Walk the inspector's classification logic by hand and assert it
        finds *some* standard label for at least one cell. If this returns
        None for every cell, the inspector is broken end-to-end."""
        season_id, gender, age_group, payload = self._find_populated_spreadsheet()

        standards_payload = response_data(self.client.get("/club/fmc/api/v1/standards"))
        standards_lookup: dict[tuple, list[dict]] = {}
        for row in standards_payload["standards"]:
            key = (row["age_group"], row["gender"], row["event"], row["course"])
            standards_lookup[key] = row["standards"]

        gender_label = {"F": "Female", "M": "Male"}[gender]
        any_label = None
        any_cell_info = None
        for athlete in payload["athletes"]:
            athlete_ag = athlete.get("age_group") or age_group
            for event, cell in self._athlete_result_cells(athlete):
                seconds = cell and cell.get("time_seconds")
                if not seconds:
                    continue
                candidates = standards_lookup.get((athlete_ag, gender_label, event, "SCY"), [])
                match = next(
                    (c for c in candidates if seconds <= float(c["seconds"])),
                    None,
                )
                if match:
                    any_label = match["label"]
                    any_cell_info = (athlete["name"], event, cell["time_text"], match["label"])
                    break
            if any_label:
                break

        self.assertIsNotNone(
            any_label,
            "Walked every athlete/event in the spreadsheet without finding any "
            "swim that resolves to a standard label. The inspector pane will "
            "always say 'No standard achieved'.",
        )

    # -- bug 3: athlete metadata the inspector reads ---------------------

    def test_athletes_have_age_group_for_inspector(self) -> None:
        """`sheet.js` `openInspectorFromCell` passes `athlete.age_group` to
        `classifyCell`. If it's blank/null the lookup short-circuits and
        the inspector renders no standard."""
        _, _, _, payload = self._find_populated_spreadsheet()
        missing = [a["name"] for a in payload["athletes"] if not a.get("age_group")]
        self.assertEqual(
            missing,
            [],
            f"{len(missing)} athletes have no age_group on the spreadsheet. "
            f"Inspector standard lookup will fail for them. First: {missing[:5]}",
        )

    # -- bug 4: swimmer detail standards classification ------------------

    def test_swimmer_detail_results_carry_standard_label(self) -> None:
        """The swimmer detail API does the classification server-side and
        ships `standard_label` / `standard_class` on each row. Verify at
        least one imported result actually got classified."""
        swimmers = response_data(self.client.get("/club/fmc/api/v1/athletes"))["swimmers"]
        self.assertGreater(len(swimmers), 0, "No swimmers returned after HY3 import.")

        any_label = None
        for s in swimmers[:20]:  # cap the scan to keep runtime sane
            detail = response_data(self.client.get(f"/club/fmc/api/v1/athletes/{s['swimmer_id']}"))
            for r in detail["results"]:
                if r.get("standard_label"):
                    any_label = (s["name"], r["event_name"], r["time_text"], r["standard_label"])
                    break
            if any_label:
                break
        self.assertIsNotNone(
            any_label,
            "Scanned 20 swimmers and found no result with a standard_label. "
            "The Results page swim cards will show no colored badges.",
        )

    # -- bug 5: relays return actual lineups ----------------------------

    def _configure_relay_roster(self):
        from datetime import date
        from swimresults.shared.season import dashboard_season_id_for_date, course_type_for_date
        from swimresults.athletes.rosters.repository import create_or_update_season_roster, upsert_roster_member
        connection = connect_test_db(self.db_path)
        connection.row_factory = sqlite3.Row
        roster_id = create_or_update_season_roster(connection, season_id=dashboard_season_id_for_date(date.today()),
            course_type=course_type_for_date(date.today()), timestamp="2026-09-07", actor="test")
        for (swimmer_id,) in connection.execute("SELECT swimmer_id FROM swimmers").fetchall():
            upsert_roster_member(connection, team_roster_id=roster_id, swimmer_id=swimmer_id, timestamp="2026-09-07", actor="test")
        connection.commit()
        connection.close()

    def test_relays_endpoint_returns_lineup(self) -> None:
        """Relay Manager should produce a non-empty lineup for at least
        one course/gender/age combo after a meet is imported."""
        self._configure_relay_roster()

        found = None
        last_payload = None
        for course in ("Y", "S", "L"):
            for gender in ("F", "M"):
                for age_group in ("15-16", "13-14", "17-18"):
                    for relay_type in ("200_free", "400_free", "200_medley", "400_medley"):
                        response = self.client.get(
                            f"/club/fmc/api/v1/reports/relays?course={course}"
                            f"&gender={gender}&age_group={age_group}&relay_type={relay_type}"
                        )
                        if response.status_code != 200:
                            continue
                        payload = response_data(response)
                        last_payload = (gender, age_group, relay_type, payload)
                        legs = payload.get("optimal", {}).get("legs") or payload.get("legs")
                        if legs and payload["optimal"]["total_seconds"] is not None:
                            found = (gender, age_group, relay_type, legs)
                            break
                    if found:
                        break
                if found:
                    break
            if found:
                break

        self.assertIsNotNone(
            found,
            f"No relay lineup returned for any combo after HY3 import. "
            f"Last response shape: {list((last_payload[3] if last_payload else {}).keys())}",
        )

    # -- bug 6: results page lists imported swimmers ---------------------

    def test_results_page_lists_imported_swimmers(self) -> None:
        """The Results sidebar should show the swimmers we just imported."""
        response = self.client.get("/club/fmc/")
        self.assertEqual(response.status_code, 200)
        swimmers = response_data(self.client.get("/club/fmc/api/v1/athletes"))["swimmers"]
        # All imported swimmers should be visible (no filter applied to /api/swimmers).
        self.assertEqual(len(swimmers), 64)

    # -- bug 7: top_cut_rows label format matches inspector lookup -------

    def test_top_cut_rows_carry_age_suffix_for_inspector(self) -> None:
        """`sheet.js` `cutText()` derives the per-athlete cut row by
        building `${baseLabel} ${illinoisAgeLabel(athlete.swimmer_age)}`
        (e.g. `"Regionals 11"`). Verify the builder emits exactly that
        label format so the inspector lookup hits.

        Exercises the builder directly to avoid depending on the imported
        HY3 file containing a swimmer in the 9-14 age range.
        """
        from swimresults.shared.time_utils import illinois_age_label
        from swimresults.results.groups.builder import build_top_cut_rows
        from swimresults.results.standards.service import spreadsheet_cut_rows

        rows = build_top_cut_rows(
            athletes=[
                {"swimmer_age": 11, "name": "Test Eleven"},
                {"swimmer_age": 12, "name": "Test Twelve"},
            ],
            gender="F",
            columns=["50 FR", "100 FR", "100 BK"],
            illinois_age_label_fn=illinois_age_label,
            spreadsheet_cut_rows_fn=spreadsheet_cut_rows,
        )
        labels = {row["label"] for row in rows}
        for required in ("Regionals 11", "Age Groups 11", "Regionals 12", "Age Groups 12"):
            self.assertIn(
                required,
                labels,
                f"Expected {required!r} in top_cut_rows labels (inspector "
                f"cutText looks it up by exact match). Got: {sorted(labels)}",
            )

    # -- bug 8: 15+ swimmers can qualify but get no cut row -------------

    def test_qualifier_flag_implies_visible_cut_row(self) -> None:
        """If any cell in a group's spreadsheet carries
        `regional_qualified=True` or `age_group_qualified=True`, the
        spreadsheet should also expose a corresponding `top_cut_rows`
        entry — otherwise the inspector and the standards band can't
        show the cut time, only the boolean badge.
        """
        seasons = response_data(self.client.get("/club/fmc/api/v1/reports/group-times/options"))["seasons"]
        for season in seasons:
            for ag in ("15-16", "17-18", "13-14", "11-12"):
                for g in ("F", "M"):
                    payload = self._spreadsheet(season["season_id"], g, ag, season["course"])
                    if not payload["athletes"]:
                        continue
                    regional_qualifier_seen = False
                    age_group_qualifier_seen = False
                    for athlete in payload["athletes"]:
                        for _, cell in self._athlete_result_cells(athlete):
                            if cell.get("regional_qualified"):
                                regional_qualifier_seen = True
                            if cell.get("age_group_qualified"):
                                age_group_qualifier_seen = True
                    if not (regional_qualifier_seen or age_group_qualifier_seen):
                        continue
                    cut_labels = {row["label"] for row in payload["top_cut_rows"]}
                    if regional_qualifier_seen:
                        self.assertTrue(
                            any("Regional" in lbl for lbl in cut_labels),
                            f"{g} {ag} has regional qualifiers but top_cut_rows has no "
                            f"Regionals row. Inspector will show 'Regionals: —' for "
                            f"non-qualifiers in this group. cut_labels={sorted(cut_labels)}",
                        )
                    if age_group_qualifier_seen:
                        self.assertTrue(
                            any("Age Group" in lbl for lbl in cut_labels),
                            f"{g} {ag} has age-group qualifiers but top_cut_rows has no "
                            f"Age Groups row. cut_labels={sorted(cut_labels)}",
                        )
                    return
        self.skipTest("No populated spreadsheet group with qualifier cells.")

    # -- bug 9: relays produce a complete optimal lineup ----------------

    def test_relay_optimal_lineup_has_four_legs(self) -> None:
        """The Relay Manager card shows an "optimal lineup" of 4 legs.
        After importing the fixture, at least one combo should produce a
        full 4-leg optimal lineup — otherwise the page is empty cards.
        """
        self._configure_relay_roster()
        last_payloads = []
        for course in ("Y", "S", "L"):
            for relay_type in ("200_free", "400_free", "200_medley", "400_medley"):
                for gender in ("F", "M"):
                    for ag in ("15-16", "17-18", "13-14"):
                        payload = response_data(self.client.get(
                            f"/club/fmc/api/v1/reports/relays?course={course}"
                            f"&gender={gender}&age_group={ag}&relay_type={relay_type}"
                        ))
                        optimal = payload.get("optimal") or {}
                        legs = optimal.get("legs") or optimal.get("swimmers") or []
                        if len(legs) == 4 and optimal.get("total_seconds") is not None:
                            return
                        last_payloads.append((relay_type, gender, ag, optimal))

        self.fail(
            "No relay/group combination produced a 4-leg optimal lineup. "
            "Sample optimal payloads: "
            + str([(t, g, ag, list((opt or {}).keys())) for t, g, ag, opt in last_payloads[:3]])
        )

    # -- bug 10: spreadsheet column ordering -----------------------------

    def test_spreadsheet_columns_include_common_events(self) -> None:
        """The spreadsheet column list is what the inspector reads to
        identify an event. Make sure key SCY events show up."""
        _, _, _, payload = self._find_populated_spreadsheet()
        cols = set(payload["columns"])
        for required in ("50 FR", "100 FR", "100 BK", "100 BR", "100 FL"):
            self.assertIn(
                required,
                cols,
                f"Spreadsheet missing common column {required!r}. Got: {sorted(cols)[:10]}",
            )


if __name__ == "__main__":
    unittest.main()
