import sqlite3
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from swimresults.fmc import MeetReference, SwimResult, Swimmer, init_db, replace_swimmer_results, upsert_swimmers
from swimresults.webapp import (
    build_spreadsheet_payload,
    classify_illinois_qualifiers,
    create_app,
    fetch_swimmer_detail,
    fetch_swimmer_summaries,
    spreadsheet_cell_payload,
    spreadsheet_cut_rows,
)


class WebAppTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "webapp.sqlite"
        connection = sqlite3.connect(self.db_path)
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
                ),
                Swimmer(
                    swimmer_id=2,
                    name="Ben Sample",
                    gender="M",
                    hometown="Hinsdale, IL",
                    roster_page=1,
                    roster_url="https://example.com/roster",
                    swimmer_url="https://example.com/swimmer/2",
                ),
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
                ),
                SwimResult(
                    swimmer_id=1,
                    meet_id=10,
                    meet_name="Spring Invite",
                    meet_date="2026-03-18",
                    season_id=29,
                    swimmer_age=15,
                    event_age="15-16",
                    event_id="2|100|Y|1",
                    event_name="100 Y Back",
                    event_course="Y",
                    event_distance=100,
                    event_stroke="2",
                    num_legs=1,
                    round_name="PRE",
                    time_text="57.10",
                    time_seconds=57.10,
                    place_text="8",
                    improvement_text=None,
                    flags=None,
                    result_url="https://example.com/results/10/time/2",
                    source_url="https://example.com/api",
                )
            ],
            synced_at="2026-03-28T12:00:00+00:00",
        )
        connection.execute("UPDATE swimmers SET last_error = ? WHERE swimmer_id = 2", ("HTTP Error 429: Too Many Requests",))
        connection.commit()
        connection.close()

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def test_fetch_swimmer_summaries_only_returns_ready_swimmers(self) -> None:
        connection = sqlite3.connect(self.db_path)
        connection.row_factory = sqlite3.Row
        swimmers = fetch_swimmer_summaries(connection)
        connection.close()
        self.assertEqual(len(swimmers), 1)
        self.assertEqual(swimmers[0]["name"], "Alice Example")
        self.assertEqual(swimmers[0]["age_group"], "15-16")

    def test_fetch_swimmer_summaries_filters_gender_and_age_group(self) -> None:
        connection = sqlite3.connect(self.db_path)
        connection.row_factory = sqlite3.Row
        swimmers = fetch_swimmer_summaries(connection, gender="F", age_group="15-16")
        no_matches = fetch_swimmer_summaries(connection, gender="M", age_group="15-16")
        connection.close()
        self.assertEqual(len(swimmers), 1)
        self.assertEqual(swimmers[0]["name"], "Alice Example")
        self.assertEqual(no_matches, [])

    def test_fetch_swimmer_detail_returns_standard_classification(self) -> None:
        connection = sqlite3.connect(self.db_path)
        connection.row_factory = sqlite3.Row
        detail = fetch_swimmer_detail(connection, 1)
        pb_detail = fetch_swimmer_detail(connection, 1, pb_only=True)
        hidden = fetch_swimmer_detail(connection, 2)
        connection.close()
        assert detail is not None
        assert pb_detail is not None
        self.assertEqual(detail["swimmer"]["status"], "ready")
        self.assertEqual(detail["swimmer"]["age_group"], "15-16")
        self.assertEqual(len(detail["results"]), 2)
        self.assertEqual(len(pb_detail["results"]), 1)
        free_result = next(result for result in detail["results"] if result["event_name"] == "100 Y Free")
        self.assertEqual(free_result["standard_label"], "AAA")
        self.assertEqual(free_result["standard_class"], "standard-aaa")
        self.assertEqual(pb_detail["results"][0]["flags"], "PB")
        self.assertIsNone(hidden)

    def test_build_spreadsheet_payload(self) -> None:
        connection = sqlite3.connect(self.db_path)
        connection.row_factory = sqlite3.Row
        payload = build_spreadsheet_payload(connection, season_id="29", gender="F", age_group="15-16")
        connection.close()
        self.assertEqual(payload["filters"]["season_label"], "25-26")
        self.assertIn("100 FR", payload["columns"])
        self.assertEqual(payload["standard_rows"][0]["label"], "B")
        self.assertEqual(len(payload["athletes"]), 1)
        self.assertEqual(payload["athletes"][0]["name"], "Alice Example")
        self.assertEqual(payload["athletes"][0]["season_best"]["100 FR"]["time_text"], "52.10")
        self.assertEqual(payload["top_cut_rows"], [])
        self.assertEqual(len(payload["athletes"][0]["meets"]), 1)
        self.assertTrue(payload["athletes"][0]["meets"][0]["participated"])

    def test_build_spreadsheet_payload_uses_current_age_group_and_full_season_meets(self) -> None:
        connection = sqlite3.connect(self.db_path)
        connection.row_factory = sqlite3.Row
        upsert_swimmers(
            connection,
            [
                Swimmer(
                    swimmer_id=3,
                    name="Cara Other",
                    gender="F",
                    hometown="Oak Brook, IL",
                    roster_page=1,
                    roster_url="https://example.com/roster",
                    swimmer_url="https://example.com/swimmer/3",
                ),
                Swimmer(
                    swimmer_id=4,
                    name="Dylan Aging",
                    gender="M",
                    hometown="Naperville, IL",
                    roster_page=1,
                    roster_url="https://example.com/roster",
                    swimmer_url="https://example.com/swimmer/4",
                ),
            ],
            synced_at="2026-03-28T12:00:00+00:00",
        )
        replace_swimmer_results(
            connection,
            swimmer_id=3,
            swimmer_age=15,
            meets=[
                MeetReference(
                    swimmer_id=3,
                    meet_id=20,
                    meet_name="April Invite",
                    meet_date="2026-04-02",
                    meet_url="https://example.com/results/20",
                    source_url="https://example.com/api",
                )
            ],
            results=[
                SwimResult(
                    swimmer_id=3,
                    meet_id=20,
                    meet_name="April Invite",
                    meet_date="2026-04-02",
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
                    time_text="54.10",
                    time_seconds=54.10,
                    place_text="3",
                    improvement_text=None,
                    flags="PB",
                    result_url="https://example.com/results/20/time/1",
                    source_url="https://example.com/api",
                ),
            ],
            synced_at="2026-03-28T12:00:00+00:00",
        )
        replace_swimmer_results(
            connection,
            swimmer_id=4,
            swimmer_age=13,
            meets=[
                MeetReference(
                    swimmer_id=4,
                    meet_id=30,
                    meet_name="Winter Invite",
                    meet_date="2026-01-11",
                    meet_url="https://example.com/results/30",
                    source_url="https://example.com/api",
                )
            ],
            results=[
                SwimResult(
                    swimmer_id=4,
                    meet_id=30,
                    meet_name="Winter Invite",
                    meet_date="2026-01-11",
                    season_id=29,
                    swimmer_age=12,
                    event_age="11-12",
                    event_id="1|100|Y|1",
                    event_name="100 Y Free",
                    event_course="Y",
                    event_distance=100,
                    event_stroke="1",
                    num_legs=1,
                    round_name="PRE",
                    time_text="58.10",
                    time_seconds=58.10,
                    place_text="2",
                    improvement_text=None,
                    flags="PB",
                    result_url="https://example.com/results/30/time/1",
                    source_url="https://example.com/api",
                ),
            ],
            synced_at="2026-03-28T12:00:00+00:00",
        )
        payload = build_spreadsheet_payload(connection, season_id="29", gender="F", age_group="15-16")
        male_payload = build_spreadsheet_payload(connection, season_id="29", gender="M", age_group="11-12")
        connection.close()
        self.assertEqual([athlete["name"] for athlete in payload["athletes"]], ["Alice Example", "Cara Other"])
        alice = payload["athletes"][0]
        self.assertEqual([meet["meet_id"] for meet in alice["meets"]], [10, 20])
        self.assertTrue(alice["meets"][0]["participated"])
        self.assertFalse(alice["meets"][1]["participated"])
        self.assertEqual(male_payload["athletes"], [])

    def test_classify_illinois_qualifiers(self) -> None:
        result = {
            "swimmer_age": 13,
            "event_distance": 100,
            "event_stroke": "1",
            "event_course": "Y",
            "time_seconds": 55.50,
        }
        classification = classify_illinois_qualifiers(result, "F")
        self.assertEqual(classification["illinois_age_label"], "13")
        self.assertEqual(classification["regional_cut"], "1:01.19")
        self.assertEqual(classification["age_group_cut"], "0:56.09")
        self.assertTrue(classification["regional_qualified"])
        self.assertTrue(classification["age_group_qualified"])

    def test_spreadsheet_cut_rows(self) -> None:
        rows = spreadsheet_cut_rows(13, "F", ["100 FR", "100 BK"])
        self.assertEqual([row["label"] for row in rows], ["Regionals", "Age Groups"])
        self.assertEqual(rows[0]["style"], "cutoff-regional")
        self.assertEqual(rows[0]["cells"]["100 FR"], "1:01.19")
        self.assertEqual(rows[1]["style"], "cutoff-age-group")
        self.assertEqual(rows[1]["cells"]["100 BK"], "1:02.99")

    def test_spreadsheet_cell_payload_includes_qualifier_flags(self) -> None:
        payload = spreadsheet_cell_payload(
            {
                "swimmer_age": 13,
                "event_distance": 100,
                "event_stroke": "1",
                "event_course": "Y",
                "time_text": "55.50",
                "time_seconds": 55.50,
            },
            "F",
        )
        self.assertEqual(payload["time_text"], "55.50")
        self.assertEqual(payload["time_seconds"], 55.50)
        self.assertTrue(payload["regional_qualified"])
        self.assertTrue(payload["age_group_qualified"])

    def test_api_routes(self) -> None:
        app = create_app(self.db_path)
        client = app.test_client()
        spreadsheet_page = client.get("/spreadsheet")
        self.assertEqual(spreadsheet_page.status_code, 200)
        swimmers_response = client.get("/api/swimmers?search=Alice&gender=F&age_group=15-16")
        self.assertEqual(swimmers_response.status_code, 200)
        self.assertEqual(len(swimmers_response.get_json()["swimmers"]), 1)
        standards_response = client.get("/api/national-standards")
        self.assertEqual(standards_response.status_code, 200)
        self.assertGreater(len(standards_response.get_json()["standards"]), 0)
        options_response = client.get("/api/spreadsheet/options")
        self.assertEqual(options_response.status_code, 200)
        self.assertEqual(options_response.get_json()["seasons"][0]["label"], "25-26")
        spreadsheet_response = client.get("/api/spreadsheet?season_id=29&gender=F&age_group=15-16")
        self.assertEqual(spreadsheet_response.status_code, 200)
        self.assertEqual(len(spreadsheet_response.get_json()["athletes"]), 1)
        detail_response = client.get("/api/swimmers/1")
        self.assertEqual(detail_response.status_code, 200)
        self.assertEqual(detail_response.get_json()["swimmer"]["name"], "Alice Example")
        self.assertEqual(detail_response.get_json()["results"][0]["standard_class"], "standard-aaa")
        pb_response = client.get("/api/swimmers/1?pb_only=1")
        self.assertEqual(pb_response.status_code, 200)
        self.assertEqual(len(pb_response.get_json()["results"]), 1)
        self.assertEqual(pb_response.get_json()["results"][0]["flags"], "PB")
        missing_response = client.get("/api/swimmers/2")
        self.assertEqual(missing_response.status_code, 404)


if __name__ == "__main__":
    unittest.main()
