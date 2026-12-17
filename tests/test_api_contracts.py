
from tests._query_helpers import response_data
import os
import re
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from tests._test_data import MeetReference, SwimResult, Swimmer, connect_test_db, init_db, replace_swimmer_results, upsert_swimmers
from werkzeug.security import generate_password_hash

os.environ.setdefault("SWIMRESULTS_LOCAL_DEV", "1")

from tests._test_auth_helpers import insert_coach_account
from tests.test_cleanup_workflows import populated
from tests.test_linked_meets import meet_entry_snapshot
from swimresults.runtime.factory import create_app

_TEST_COACH_PASSWORD = "1234"
_TEST_COACH_PASSWORD_HASH = generate_password_hash(_TEST_COACH_PASSWORD)


def test_meet_entry_scope_uses_saved_group_and_keeps_meet_date_age_and_hidden_entries(meet_entry_snapshot):
    from swimresults.imports.repository import upsert_identity_profile
    from swimresults.platform.database import connect_results_db
    from tests.test_submission_api import headers
    fixture, _, client, meet_id = meet_entry_snapshot
    with connect_results_db(fixture.db_path,club_slug='fmc') as connection:
        upsert_identity_profile(connection,1,first_name='Alice',last_name='Example',preferred_name='',birth_date='2014-03-19',updated_at='2026-01-01')
        connection.execute("UPDATE coach_accounts SET scope_gender='F',scope_age_group='11' WHERE club_slug='fmc'")
    fixture._configure_roster(season_id=29, course_type='short', swimmer_ids=(1,2,3,4,5,6,8))
    url = f'/club/fmc/api/v1/meets/{meet_id}/entry-sheet'
    sheet = client.get(url+'?gender=M&age_group=15-16').json['data']
    assert sheet['filters'] == {'gender':'F','age_groups':['11']}
    assert [(row['swimmer_id'],row['swimmer_age'],row['age_group']) for row in sheet['swimmers']] == [(1,11,'11')]
    assert [row['event_key'] for row in sheet['entries']] == ['100 BK','100 FR','50 FR']
    assert sheet['can_edit'] is False
    with connect_results_db(fixture.db_path,club_slug='fmc') as connection:
        from swimresults.meets.repository import create_planned_meet
        from swimresults.meets.service import validate_meet_form
        editable_id = create_planned_meet(connection, validate_meet_form(
            {'name':'Unlinked plan','start_date':'2026-03-18','course':'Y'}, timestamp='2026-01-01', actor='test'))
        connection.execute("""INSERT INTO planned_meet_entries(planned_meet_id,swimmer_id,event_key,entry_status,updated_at,updated_by)
            SELECT ?,swimmer_id,event_key,entry_status,updated_at,updated_by FROM planned_meet_entries
            WHERE planned_meet_id=?""", (editable_id,meet_id))
    saved = client.post(f'/club/fmc/api/v1/meets/{editable_id}/entries',json={'entries':[],'gender':'M','age_groups':['15-16']},headers=headers(client))
    assert saved.status_code == 200 and saved.json['data']['saved'] == 0
    with connect_results_db(fixture.db_path,club_slug='fmc') as connection:
        rows = connection.execute('SELECT swimmer_id,event_key FROM planned_meet_entries WHERE planned_meet_id=? ORDER BY swimmer_id,event_key',(editable_id,)).fetchall()
        assert [tuple(row) for row in rows] == [(2,'100 BK'),(5,'50 FR'),(5,'999 ZZ'),(6,'50 FR'),(7,'50 FR')]
    forbidden = client.post(f'/club/fmc/api/v1/meets/{editable_id}/entries',json={'entries':[{'swimmer_id':2,'event_key':'50 FR'}]},headers=headers(client))
    assert forbidden.status_code == 400
    with connect_results_db(fixture.db_path,club_slug='fmc') as connection:
        connection.execute("UPDATE coach_accounts SET scope_gender='',scope_age_group='' WHERE club_slug='fmc'")
    entries = client.get(url).json['data']['entries']
    assert entries == [
        {'swimmer_id':1,'event_key':'100 BK'}, {'swimmer_id':1,'event_key':'100 FR'},
        {'swimmer_id':1,'event_key':'50 FR'},
    ]
    with connect_results_db(fixture.db_path,club_slug='fmc') as connection:
        connection.execute("UPDATE coach_accounts SET scope_gender='F',scope_age_group='11' WHERE club_slug='fmc'")
        connection.execute("UPDATE planned_meets SET start_date='2026-03-19' WHERE planned_meet_id=?",(meet_id,))
    assert [(row['swimmer_id'],row['swimmer_age']) for row in client.get(url).json['data']['swimmers']] == [(1,12)]
    with connect_results_db(fixture.db_path,club_slug='fmc') as connection:
        connection.execute("UPDATE coach_accounts SET scope_age_group='12' WHERE club_slug='fmc'")
    assert client.get(url).json['data']['swimmers'] == []
    with connect_results_db(fixture.db_path,club_slug='fmc') as connection:
        connection.execute("UPDATE planned_meets SET start_date='2026-03-20' WHERE planned_meet_id=?",(meet_id,))
    assert client.get(url).json['data']['swimmers'] == []


def test_group_times_family_options_and_report_follow_live_scope(populated):
    from unittest.mock import patch
    from swimresults.platform.database import connect_results_db
    from swimresults.results.groups import options

    fixture, app, coach = populated
    fixture._configure_roster(season_id=29, course_type="short", swimmer_ids=(1,))
    token = fixture._csrf_token(coach, "/club/fmc/share-links")
    created = coach.post("/club/fmc/share-links", data={
        "csrf_token": token, "label": "Group scope", "expires_hours": "24",
        "share_scope": "spreadsheet_group", "allowed_season_id": "29",
        "allowed_gender": "F", "allowed_age_group": "15-16",
    }, follow_redirects=True)
    assert created.status_code == 200
    path = re.search(r"/club/fmc/share/access/[A-Za-z0-9_-]+", created.text).group(0)
    parent = app.test_client()
    assert parent.get(path).status_code == 302
    with patch.object(options, "fetch_spreadsheet_season_courses", wraps=options.fetch_spreadsheet_season_courses) as discovery:
        response = parent.get("/club/fmc/api/v1/reports/group-times/options")
        assert response.status_code == 200 and "no-store" in response.headers["Cache-Control"]
        assert discovery.call_args.kwargs == {"allowed_season_id": 29}
    assert [row["id"] for row in response.json["data"]["seasons"]] == ["29:L", "29:Y"]
    assert response.json["data"]["default_season"] == "29:L"
    edit = parent.get("/club/fmc/api/v1/reports/group-times?season=29:Y&age_group=15-16&edit_entries=1")
    assert edit.status_code == 403 and edit.json["error"]["code"] == "forbidden"
    report = parent.get("/club/fmc/api/v1/reports/group-times?season=30:Y&gender=M&age_group=11-12")
    data = report.json["data"]
    assert data["filters"]["season_id"] == 29 and data["filters"]["gender"] == "F"
    assert data["filters"]["age_groups"] == ["15-16"]
    assert [row["swimmer_id"] for row in data["athletes"]] == [1]
    assert data["athletes"][0]["meets"][0]["cells"]["100 FR"]["time_text"] == "52.10"
    with connect_results_db(fixture.db_path, club_slug="fmc") as connection:
        connection.execute("UPDATE share_links SET allowed_gender='M' WHERE label='Group scope'")
    changed = parent.get("/club/fmc/api/v1/reports/group-times?season=29:Y&gender=F&age_group=15-16")
    assert changed.json["data"]["filters"]["gender"] == "M"
    assert changed.json["data"]["athletes"] == []
    assert parent.get("/club/rise/api/v1/reports/group-times/options").status_code == 401


class ApiContractTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "contracts.sqlite"
        self.hy3_db_path = self.db_path

        connection = connect_test_db(self.db_path)
        init_db(connection)
        upsert_swimmers(
            connection,
            [
                Swimmer(
                    swimmer_id=1,
                    name="Alice Example",
                    gender="F",
                    hometown="Downers Grove, IL",
                    roster_page=1,
                    roster_url="https://example.com/roster",
                    swimmer_url="https://example.com/swimmer/1",
                )
            ],
            synced_at="2026-03-28T12:00:00+00:00",
        )
        replace_swimmer_results(
            connection,
            swimmer_id=1,
            swimmer_age=15,
            meets=[
                MeetReference(
                    swimmer_id=1,
                    meet_id=10,
                    meet_name="Spring Invite",
                    meet_date="2026-03-18",
                    meet_url="https://example.com/results/10",
                    source_url="https://example.com/api",
                )
            ],
            results=[
                SwimResult(
                    swimmer_id=1,
                    meet_id=10,
                    meet_name="Spring Invite",
                    meet_date="2026-03-18",
                    season_id=29,
                    swimmer_age=15,
                    event_age="15-16",
                    event_id="1|100|Y|1",
                    event_name="100 Y Free",
                    event_course="Y",
                    event_distance=100,
                    event_stroke="1",
                    num_legs=1,
                    round_name="PRE",
                    time_text="52.10",
                    time_seconds=52.10,
                    place_text="5",
                    improvement_text=None,
                    flags="PB",
                    result_url="https://example.com/results/10/time/1",
                    source_url="https://example.com/api",
                )
            ],
            synced_at="2026-03-28T12:00:00+00:00",
        )
        connection.close()

        self.app = create_app(self.db_path)
        self.client = self.app.test_client()
        insert_coach_account(
            self.db_path,
            email="example@example.com",
            password_hash=_TEST_COACH_PASSWORD_HASH,
            club_slug="fmc",
            is_active=1,
        )

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def _csrf_token(self, path: str) -> str:
        response = self.client.get(path)
        self.assertEqual(response.status_code, 200)
        html = response.data.decode("utf-8")
        marker = 'name="csrf_token" value="'
        self.assertIn(marker, html)
        return html.split(marker, 1)[1].split('"', 1)[0]

    def _coach_login(self) -> None:
        csrf_token = self._csrf_token("/login")
        response = self.client.post(
            "/login",
            data={"csrf_token": csrf_token, "email": "example@example.com", "password": "1234"},
            follow_redirects=False,
        )
        self.assertEqual(response.status_code, 302)

    def test_swimmers_contract(self) -> None:
        self._coach_login()
        response = self.client.get("/club/fmc/api/v1/athletes")
        self.assertEqual(response.status_code, 200)

        payload = response_data(response)
        self.assertEqual(set(payload.keys()), {"swimmers"})
        self.assertIsInstance(payload["swimmers"], list)
        self.assertGreaterEqual(len(payload["swimmers"]), 1)

        swimmer = payload["swimmers"][0]
        self.assertEqual(
            set(swimmer.keys()),
            {
                "swimmer_id",
                "name",
                "gender",
                "swimmer_age",
                "last_synced_at",
                "last_error",
                "result_count",
                "event_count",
                "meet_count",
                "latest_meet_date",
                "courses",
                "status",
                "age_group",
                "eligibility_age", "current_groups", "group_age", "group_basis_date",
                "group_basis_kind", "group_basis_source",
            },
        )
        self.assertIsInstance(swimmer["swimmer_id"], int)
        self.assertIsInstance(swimmer["name"], str)
        self.assertIsInstance(swimmer["gender"], str)
        self.assertTrue(swimmer["swimmer_age"] is None or isinstance(swimmer["swimmer_age"], int))
        self.assertTrue(swimmer["last_synced_at"] is None or isinstance(swimmer["last_synced_at"], str))
        self.assertTrue(swimmer["last_error"] is None or isinstance(swimmer["last_error"], str))
        self.assertIsInstance(swimmer["result_count"], int)
        self.assertIsInstance(swimmer["event_count"], int)
        self.assertIsInstance(swimmer["meet_count"], int)
        self.assertTrue(swimmer["latest_meet_date"] is None or isinstance(swimmer["latest_meet_date"], str))
        self.assertIsInstance(swimmer["courses"], list)
        self.assertTrue(all(isinstance(item, str) for item in swimmer["courses"]))
        self.assertIsInstance(swimmer["status"], str)
        self.assertTrue(swimmer["age_group"] is None or isinstance(swimmer["age_group"], str))

    def test_swimmer_detail_contract(self) -> None:
        self._coach_login()
        response = self.client.get("/club/fmc/api/v1/athletes/1")
        self.assertEqual(response.status_code, 200)

        payload = response_data(response)
        self.assertEqual(
            set(payload.keys()),
            {"swimmer", "results", "available_season_options", "available_meets", "available_age_groups", "filters"},
        )

        swimmer = payload["swimmer"]
        self.assertEqual(
            set(swimmer.keys()),
            {
                "swimmer_id",
                "name",
                "gender",
                "swimmer_age",
                "last_synced_at",
                "last_error",
                "result_count",
                "event_count",
                "meet_count",
                "status",
                "age_group",
                "eligibility_age", "current_groups", "group_age", "group_basis_date",
                "group_basis_kind", "group_basis_source",
            },
        )
        self.assertIsInstance(payload["results"], list)
        self.assertGreaterEqual(len(payload["results"]), 1)
        result = payload["results"][0]
        self.assertEqual(
            set(result.keys()),
            {
                "meet_id",
                "season_id",
                "swimmer_age",
                "current_swimmer_age",
                "competition_age",
                "history_age_group",
                "event_age",
                "event_id",
                "event_name",
                "event_course",
                "event_distance",
                "event_stroke",
                "num_legs",
                "round_name",
                "time_text",
                "time_seconds",
                "place_text",
                "improvement_text",
                "flags",
                "result_url",
                "source_url",
                "meet_name",
                "meet_date",
                "is_manual_pb",
                "standard_label",
                "standard_class",
                "standard_appearance",
                "age_group",
                "standard_profile",
                "standards_basis",
                "current_comparison",
                "illinois_age_label",
                "regional_cut",
                "regional_qualified",
                "age_group_cut",
                "age_group_qualified",
                "senior_cuts",
            },
        )
        self.assertIsInstance(result["senior_cuts"], list)

        self.assertIsInstance(payload["available_season_options"], list)
        self.assertTrue(all(set(item) == {"value", "season_id", "course_type", "label"} for item in payload["available_season_options"]))
        self.assertIsInstance(payload["available_meets"], list)
        self.assertTrue(all(set(item) == {"meet_id", "name", "start_date"} for item in payload["available_meets"]))
        self.assertIsInstance(payload["available_age_groups"], list)
        self.assertTrue(all(isinstance(item, str) for item in payload["available_age_groups"]))
        self.assertEqual(set(payload["filters"]), {"season_key", "meet_ids", "pb_only"})

    def test_detail_preserves_recorded_ages_for_multiple_events(self) -> None:
        connection = connect_test_db(self.db_path)
        connection.execute("""
            INSERT INTO results (swimmer_id, meet_id, season_id, swimmer_age, event_id,
                event_name, event_course, event_distance, event_stroke, num_legs,
                round_name, time_text, time_seconds, flags, source_url)
            SELECT swimmer_id, meet_id, season_id, swimmer_age, '1|50|Y|1',
                '50 Y Free', event_course, 50, event_stroke, num_legs,
                round_name, '25.00', 25.0, flags, source_url
            FROM results WHERE swimmer_id=1 LIMIT 1
        """)
        connection.commit()
        connection.close()
        self._coach_login()
        response = self.client.get("/club/fmc/api/v1/athletes/1")
        self.assertEqual(response.status_code, 200)
        results = response_data(response)["results"]
        self.assertEqual(sorted(row["time_seconds"] for row in results), [25.0, 52.1])
        self.assertEqual([(row["current_swimmer_age"], row["history_age_group"]) for row in results],
                         [(15, "15-16"), (15, "15-16")])
        self.assertEqual([row["swimmer_age"] for row in results], [15, 15])
        self.assertEqual([row["standards_basis"]["recorded_age"] for row in results], [15, 15])
        self.assertEqual([row["standards_basis"]["national"]["source_season"] for row in results],
                         ["2024-2028", "2024-2028"])

    def test_swimmer_analysis_contract(self) -> None:
        self._coach_login()
        response = self.client.get("/club/fmc/api/v1/athletes/1?include=history,standards")
        self.assertEqual(response.status_code, 200)
        data = response_data(response)
        self.assertIn("results", data)
        self.assertEqual(data["swimmer"]["swimmer_id"], data["history"]["swimmer"]["swimmer_id"])
        payload = data["history"]
        self.assertEqual(
            set(payload.keys()),
            {
                "swimmer",
                "available_events",
                "selection",
                "swims",
                "national_standards",
                "illinois_cuts",
            },
        )
        self.assertEqual(
            set(payload["swimmer"].keys()),
            {"swimmer_id", "name", "gender", "swimmer_age", "age_group", "current_groups"},
        )
        self.assertEqual(
            set(payload["selection"].keys()),
            {"event_name", "course", "course_label"},
        )
        self.assertIsInstance(payload["available_events"], list)
        if payload["available_events"]:
            self.assertEqual(
                set(payload["available_events"][0].keys()),
                {"event_name", "course", "course_label", "swim_count", "pb_seconds"},
            )
        self.assertIsInstance(payload["swims"], list)
        if payload["swims"]:
            self.assertEqual(
                set(payload["swims"][0].keys()),
                {
                    "meet_id",
                    "meet_name",
                    "meet_date",
                    "season_id",
                    "round_name",
                    "place_text",
                    "flags",
                    "time_seconds",
                    "time_text",
                    "swimmer_age",
                    "age_group",
                    "standard_label",
                    "standard_class",
                    "standard_appearance",
                    "standards_basis",
                    "regional_qualified",
                    "age_group_qualified",
                    "senior_cuts",
                },
            )
        self.assertIsInstance(payload["national_standards"], list)
        if payload["national_standards"]:
            self.assertEqual(
                set(payload["national_standards"][0].keys()),
                {"label", "seconds", "time", "appearance"},
            )
        self.assertEqual(
            set(payload["illinois_cuts"].keys()),
            {"illinois_age_label", "regional", "age_group", "senior"},
        )
        self.assertIsInstance(payload["illinois_cuts"]["senior"], list)

    def test_swimmer_analysis_404_for_unknown_swimmer(self) -> None:
        self._coach_login()
        response = self.client.get("/club/fmc/api/v1/athletes/999999?include=history,standards")
        self.assertEqual(response.status_code, 404)

    def test_spreadsheet_options_contract(self) -> None:
        self._coach_login()
        response = self.client.get("/club/fmc/api/v1/reports/group-times/options")
        self.assertEqual(response.status_code, 200)

        payload = response_data(response)
        self.assertEqual(
            set(payload.keys()),
            {"seasons", "genders", "age_groups", "default_season"},
        )
        self.assertIsInstance(payload["default_season"], str)
        self.assertIsInstance(payload["seasons"], list)
        self.assertIsInstance(payload["genders"], list)
        self.assertIsInstance(payload["age_groups"], list)
        if payload["seasons"]:
            self.assertEqual(set(payload["seasons"][0].keys()), {"id", "season_id", "course", "label"})
            self.assertIsInstance(payload["seasons"][0]["id"], str)
            self.assertIsInstance(payload["seasons"][0]["season_id"], int)
            self.assertIsInstance(payload["seasons"][0]["course"], str)
            self.assertIsInstance(payload["seasons"][0]["label"], str)
        if payload["genders"]:
            self.assertEqual(set(payload["genders"][0].keys()), {"value", "label"})
            self.assertIsInstance(payload["genders"][0]["value"], str)
            self.assertIsInstance(payload["genders"][0]["label"], str)
        self.assertTrue(all(isinstance(item, str) for item in payload["age_groups"]))

    def test_spreadsheet_contract(self) -> None:
        self._coach_login()
        response = self.client.get("/club/fmc/api/v1/reports/group-times?season_id=29&gender=F&age_group=15-16")
        self.assertEqual(response.status_code, 200)

        payload = response_data(response)
        self.assertEqual(set(payload.keys()), {"filters", "columns", "standard_rows", "top_cut_rows", "athletes"})

        filters = payload["filters"]
        self.assertEqual(set(filters.keys()), {"season_id", "season_label", "previous_season_id", "previous_season_label", "gender", "age_group", "age_groups", "course", "course_code"})
        self.assertEqual(filters["age_groups"], ["15-16"])
        self.assertTrue(filters["season_id"] is None or isinstance(filters["season_id"], int))
        self.assertIsInstance(filters["season_label"], str)
        self.assertIsInstance(filters["gender"], str)
        self.assertIsInstance(filters["age_group"], str)
        self.assertIsInstance(filters["course"], str)
        self.assertIsInstance(filters["course_code"], str)

        self.assertIsInstance(payload["columns"], list)
        self.assertTrue(all(isinstance(item, str) for item in payload["columns"]))

        self.assertIsInstance(payload["standard_rows"], list)
        if payload["standard_rows"]:
            self.assertEqual(set(payload["standard_rows"][0].keys()), {"label", "cells", "appearance"})
            self.assertIsInstance(payload["standard_rows"][0]["label"], str)
            self.assertIsInstance(payload["standard_rows"][0]["cells"], dict)
            self.assertEqual(set(payload["standard_rows"][0]["appearance"]), {"color", "bold", "italic", "underline"})

        self.assertIsInstance(payload["top_cut_rows"], list)
        if payload["top_cut_rows"]:
            self.assertEqual(set(payload["top_cut_rows"][0].keys()), {"label", "season", "style", "meet_level", "cells", "appearance"})
            self.assertIsInstance(payload["top_cut_rows"][0]["label"], str)
            self.assertIsInstance(payload["top_cut_rows"][0]["style"], str)
            self.assertIsInstance(payload["top_cut_rows"][0]["cells"], dict)

        self.assertIsInstance(payload["athletes"], list)
        self.assertGreaterEqual(len(payload["athletes"]), 1)
        athlete = payload["athletes"][0]
        self.assertEqual(
            set(athlete.keys()),
            {
                "swimmer_id",
                "name",
                "swimmer_age",
                "current_swimmer_age",
                "illinois_ages",
                "gender",
                "age_group",
                "current_groups",
                "group_age",
                "competition_age",
                "group_basis_date",
                "group_basis_kind",
                "group_basis_source",
                "previous_best",
                "meets",
            },
        )
        self.assertEqual(athlete["current_groups"], ["15-16"])
        self.assertEqual(athlete["group_age"], 15)
        self.assertIsNone(athlete["group_basis_date"])
        self.assertEqual(athlete["group_basis_kind"], "imported_age")
        self.assertIsNone(athlete["group_basis_source"])
        self.assertIsInstance(athlete["previous_best"], dict)
        for value in athlete["previous_best"].values():
            self.assertEqual(
                set(value.keys()),
                {
                    "time_text",
                    "time_seconds",
                    "round_name",
                    "meet_name",
                    "meet_date",
                    "illinois_age_label",
                    "regional_cut",
                    "regional_qualified",
                    "age_group_cut",
                    "age_group_qualified",
                    "senior_cuts",
                    "standard_label",
                    "standard_class",
                "standard_appearance",
                    "is_manual_pb",
                    "manual_pb_season_id",
                    "age_group",
                    "standard_profile",
                    "standards_basis",
                    "standard_seconds",
                    "next_standard",
                },
            )
            self.assertIsInstance(value["senior_cuts"], list)

        self.assertIsInstance(athlete["meets"], list)
        if athlete["meets"]:
            meet = athlete["meets"][0]
            self.assertEqual(
                set(meet.keys()),
                {
                    "meet_key",
                    "meet_id",
                    "planned_meet_id",
                    "meet_name",
                    "meet_date",
                    "cells",
                    "participated",
                    "is_planned",
                },
            )
            self.assertIsInstance(meet["cells"], dict)
            self.assertIsInstance(meet["participated"], bool)
            for value in meet["cells"].values():
                self.assertEqual(
                    set(value.keys()),
                    {
                        "time_text",
                        "time_seconds",
                        "round_name",
                        "rounds",
                        "meet_name",
                        "meet_date",
                        "illinois_age_label",
                        "regional_cut",
                        "regional_qualified",
                        "age_group_cut",
                        "age_group_qualified",
                        "senior_cuts",
                        "standard_label",
                        "standard_class",
                "standard_appearance",
                        "is_manual_pb",
                        "manual_pb_season_id",
                        "age_group",
                        "standard_profile",
                        "standards_basis",
                        "standard_seconds",
                        "next_standard",
                    },
                )
                self.assertIsInstance(value["senior_cuts"], list)

    def test_national_standards_contract(self) -> None:
        self._coach_login()
        response = self.client.get("/club/fmc/api/v1/standards")
        self.assertEqual(response.status_code, 200)

        payload = response_data(response)
        self.assertEqual(set(payload.keys()), {"standards"})
        self.assertIsInstance(payload["standards"], list)
        self.assertGreaterEqual(len(payload["standards"]), 1)
        first = payload["standards"][0]
        self.assertEqual(set(first.keys()), {"age_group", "gender", "event", "course", "standards"})
        self.assertIsInstance(first["age_group"], str)
        self.assertIsInstance(first["gender"], str)
        self.assertIsInstance(first["event"], str)
        self.assertIsInstance(first["course"], str)
        self.assertIsInstance(first["standards"], list)
        self.assertGreaterEqual(len(first["standards"]), 1)
        first_cut = first["standards"][0]
        self.assertEqual(set(first_cut.keys()), {"label", "time", "seconds", "appearance"})
        self.assertIsInstance(first_cut["label"], str)
        self.assertIsInstance(first_cut["time"], str)
        self.assertIsInstance(first_cut["seconds"], float)
        self.assertEqual(set(first_cut["appearance"]), {"color", "bold", "italic", "underline"})
        self.assertEqual(first_cut["appearance"], {"color": "#cccccc", "bold": False, "italic": False, "underline": False})

    def test_relays_contract(self) -> None:
        self._coach_login()
        response = self.client.get("/club/fmc/api/v1/reports/relays?course=Y&gender=F&age_group=15-16&relay_type=400_free")
        self.assertEqual(response.status_code, 200)

        payload = response_data(response)
        self.assertEqual(
            set(payload.keys()),
            {"relay_type", "filters", "warning", "optimal", "alternates", "available_swimmers"},
        )
        self.assertIsInstance(payload["relay_type"], str)
        self.assertIsInstance(payload["filters"], dict)
        self.assertTrue(payload["warning"] is None or isinstance(payload["warning"], str))

        optimal = payload["optimal"]
        self.assertEqual(set(optimal.keys()), {"total_seconds", "total_display", "legs"})
        self.assertTrue(optimal["total_seconds"] is None or isinstance(optimal["total_seconds"], (int, float)))
        self.assertTrue(optimal["total_display"] is None or isinstance(optimal["total_display"], str))
        self.assertIsInstance(optimal["legs"], list)
        if optimal["legs"]:
            leg = optimal["legs"][0]
            self.assertEqual(
                set(leg.keys()),
                {"stroke", "swimmer_id", "swimmer", "time_seconds", "time_display", "meet_name"},
            )

        self.assertIsInstance(payload["alternates"], list)
        self.assertIsInstance(payload["available_swimmers"], list)


if __name__ == "__main__":
    unittest.main()


def test_known_api_success_skips_body_decode_and_unmarked_responses_normalize(populated):
    from flask import jsonify
    from unittest.mock import patch
    from swimresults.api.http import success

    fixture, _, _ = populated
    app = create_app(fixture.db_path)
    app.add_url_rule('/club/<club_slug>/api/v1/test-envelope', 'test_envelope',
                     lambda: success({'items': [1, 2]}, 201, meta={'source': 'test'}))
    app.add_url_rule('/club/<club_slug>/api/v1/test-unmarked', 'test_unmarked',
                     lambda: (jsonify(items=[1, 2]), 202))
    client = app.test_client()
    fixture._coach_login(client)
    with patch.object(app.response_class, 'get_json', autospec=True,
                      side_effect=app.response_class.get_json) as decode:
        response = client.get('/club/fmc/api/v1/test-envelope')
        assert response.status_code == 201
        assert decode.call_count == 0
    assert response.json == {'data': {'items': [1, 2]}, 'error': None,
                             'meta': {'source': 'test', 'request_id': response.headers['X-Request-ID']}}
    with patch.object(app.response_class, 'get_json', autospec=True,
                      side_effect=app.response_class.get_json) as decode:
        response = client.get('/club/fmc/api/v1/test-unmarked')
        assert decode.call_count == 1
    assert response.status_code == 202
    assert response.json == {'data': {'items': [1, 2]}, 'error': None,
                             'meta': {'request_id': response.headers['X-Request-ID']}}
    assert response.headers['Cache-Control'] == 'private, no-store'
    assert 'Cookie' in response.vary
    head = client.head('/club/fmc/api/v1/test-unmarked')
    assert head.status_code == 202 and head.data == b''
    assert head.headers['Content-Length'] == response.headers['Content-Length']


def test_standards_encode_once_revalidate_before_success_and_keep_live_meta(populated):
    import gzip
    import json
    from unittest.mock import patch
    from swimresults.api import dispatcher
    from swimresults.platform.database import connect_results_db

    fixture, app, client = populated
    path = '/club/fmc/api/v1/standards'
    original_encode = app.json.dumps
    with patch.object(app.json, 'dumps', wraps=original_encode) as encode:
        plain = client.get(path)
    assert plain.status_code == 200
    fragment_calls = [call for call in encode.call_args_list
                      if isinstance(call.args[0], dict) and 'standards' in call.args[0]]
    envelope_calls = [call for call in encode.call_args_list
                      if isinstance(call.args[0], dict) and 'data' in call.args[0]]
    assert len(fragment_calls) == 1 and not envelope_calls
    data = plain.json['data']
    etag = plain.headers['ETag']
    again = client.get(path)
    assert again.json['data'] == data and again.headers['ETag'] == etag
    assert again.json['meta']['request_id'] != plain.json['meta']['request_id']
    for validator in (etag, 'W/' + etag, '"stale", W/' + etag, '*'):
        with patch.object(dispatcher, 'success', wraps=dispatcher.success) as construct:
            cached = client.get(path, headers={'If-None-Match': validator, 'Accept-Encoding': 'gzip'})
        assert cached.status_code == 304 and cached.data == b''
        assert construct.call_count == 0
        assert cached.headers['ETag'] == etag
        assert cached.headers['Cache-Control'] == 'private, no-cache'
        assert {'Cookie', 'Accept-Encoding'} <= set(cached.vary)
        assert cached.headers['X-Request-ID']
        assert 'Content-Encoding' not in cached.headers
    stale = client.get(path, headers={'If-None-Match': '"stale"'})
    assert stale.status_code == 200 and stale.json['data'] == data
    compressed = client.get(path, headers={'Accept-Encoding': 'gzip'})
    assert compressed.headers['ETag'] == 'W/' + etag
    assert json.loads(gzip.decompress(compressed.data))['data'] == data
    head = client.head(path)
    assert head.status_code == 200 and head.data == b''
    assert head.headers['ETag'] == etag
    assert head.headers['Content-Length'] == plain.headers['Content-Length']
    assert client.head(path, headers={'If-None-Match': etag}).status_code == 304
    with connect_results_db(fixture.db_path, club_slug='fmc') as c:
        c.execute("UPDATE coach_accounts SET scope_gender='M' WHERE club_slug='fmc'")
    scoped = client.get(path)
    assert scoped.headers['ETag'] == etag and scoped.json['data'] == data
    assert scoped.json['meta']['effective_scope']['gender'] == 'M'
    with connect_results_db(fixture.db_path, club_slug='fmc') as c:
        c.execute("UPDATE coach_accounts SET is_active=0 WHERE club_slug='fmc'")
    revoked = client.get(path, headers={'If-None-Match': etag})
    assert revoked.status_code == 401
    assert revoked.json['data'] is None and revoked.json['error']['code'] == 'unauthenticated'
    assert revoked.headers['Cache-Control'] == 'private, no-store'


def test_standards_changed_public_data_invalidates_etag_and_limits_are_structured(populated, monkeypatch):
    from dataclasses import replace
    from swimresults.api.registry import QUERY_SPECS
    from swimresults.platform.database import connect_results_db

    fixture, _, client = populated
    path = '/club/fmc/api/v1/standards'
    first = client.get(path)
    with connect_results_db(fixture.db_path, club_slug='fmc') as connection:
        connection.execute("UPDATE main.time_standards SET seconds=seconds+0.01")
    changed = client.get(path, headers={'If-None-Match': first.headers['ETag']})
    assert changed.status_code == 200
    assert changed.headers['ETag'] != first.headers['ETag']
    assert changed.json['data'] != first.json['data']
    monkeypatch.setitem(QUERY_SPECS, 'standards.list', replace(QUERY_SPECS['standards.list'], maximum_rows=0))
    limited = client.get(path, headers={'If-None-Match': changed.headers['ETag']})
    assert limited.status_code == 422
    assert limited.json == {
        'data': None, 'error': {'code': 'query_limit', 'message': 'This selection is too large. Choose a smaller roster or result filter.', 'details': {}},
        'meta': {'request_id': limited.headers['X-Request-ID']},
    }
    assert limited.headers['Cache-Control'] == 'private, no-store'
    assert 'ETag' not in limited.headers


def test_standards_conditional_family_access_rechecks_live_link_and_tenant(populated):
    import re
    from datetime import UTC, datetime
    from swimresults.platform.database import connect_results_db

    fixture, app, coach = populated
    csrf = fixture._csrf_token(coach, '/club/fmc/share-links')
    created = coach.post('/club/fmc/share-links', data={
        'csrf_token': csrf, 'label': 'Conditional reference', 'expires_option': 'never',
        'share_scope': 'results_page', 'allowed_gender': 'F',
    }, follow_redirects=True)
    link = re.search(r'/club/fmc/share/access/[A-Za-z0-9_-]+', created.text).group(0)
    parent = app.test_client()
    assert parent.get(link).status_code == 302
    path = '/club/fmc/api/v1/standards'
    first = parent.get(path)
    assert first.status_code == 200
    assert first.json['meta']['effective_scope']['gender'] == 'F'
    assert first.json['data'] == coach.get(path).json['data']
    headers = {'If-None-Match': first.headers['ETag']}
    assert parent.get(path, headers=headers).status_code == 304
    assert parent.get('/club/rise/api/v1/standards', headers=headers).status_code == 401
    with connect_results_db(fixture.db_path, club_slug='fmc') as connection:
        connection.execute("UPDATE share_links SET revoked_at=? WHERE label='Conditional reference'", (datetime.now(UTC).isoformat(),))
    revoked = parent.get(path, headers=headers)
    assert revoked.status_code == 401 and revoked.json['data'] is None
    assert revoked.headers['Cache-Control'] == 'private, no-store'
    assert 'ETag' not in revoked.headers
