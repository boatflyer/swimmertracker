from tests._submission_helpers import upload_review
import os
import re
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from tests._test_data import MeetReference, SwimResult, Swimmer, connect_test_db, init_db, replace_swimmer_results, upsert_swimmers
from werkzeug.security import generate_password_hash

os.environ.setdefault("SWIMRESULTS_LOCAL_DEV", "1")

from tests._test_auth_helpers import insert_coach_account
from swimresults.runtime.factory import create_app

_TEST_COACH_PASSWORD = "1234"
_TEST_COACH_PASSWORD_HASH = generate_password_hash(_TEST_COACH_PASSWORD)


def build_d1_line(
    *,
    gender: str = "F",
    source_member_number: str = "12345",
    last_name: str = "Doe",
    first_name: str = "Jane",
    preferred_name: str = "Janie",
    middle_initial: str = "Q",
    age: str = "14",
    usaswimming_id: str = "ABCDEF12345678",
    dob: str = "05092011",
    team_code: str = "ILFMC",
) -> str:
    chars = [" "] * 130
    chars[0:2] = list("D1")
    chars[2:3] = list(gender[:1].ljust(1))
    chars[3:8] = list(source_member_number[:5].ljust(5))
    chars[8:28] = list(last_name[:20].ljust(20))
    chars[28:48] = list(first_name[:20].ljust(20))
    chars[48:68] = list(preferred_name[:20].ljust(20))
    chars[68:69] = list(middle_initial[:1].ljust(1))
    chars[69:71] = list(age[:2].ljust(2))
    chars[71:85] = list(usaswimming_id[:14].ljust(14))
    chars[87:95] = list(dob[:8].ljust(8))
    chars[95:100] = list(team_code[:5].ljust(5))
    return "".join(chars)


class AuthMatrixTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "matrix.sqlite"
        self.hy3_db_path = self.db_path
        self.upload_dir = self.db_path.parent / "hy3_uploads" / "fmc"
        self.upload_dir.mkdir(parents=True)
        self.hy3_path = self.upload_dir / "sample.hy3"
        self.hy3_path.write_text(build_d1_line(last_name="Example", first_name="Alice"), encoding="latin-1")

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
        demo = Path(self.tmpdir.name) / "demo"
        demo.mkdir()
        (demo / "index.html").write_text("<!doctype html><title>Demo</title>")
        self.app.config["DEMO_DIR"] = str(demo)
        # Coach login now requires a real DB account (the env override was removed).
        for slug in ("fmc", "rise"):
            insert_coach_account(
                self.db_path,
                email="example@example.com",
                password_hash=_TEST_COACH_PASSWORD_HASH,
                club_slug=slug,
                is_active=1,
            )

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def _csrf_token(self, client: Any, path: str) -> str:
        response = client.get(path)
        self.assertEqual(response.status_code, 200)
        html = response.data.decode("utf-8")
        match = re.search(r'name="csrf_token" value="([^"]+)"', html)
        self.assertIsNotNone(match)
        return match.group(1)

    def _coach_login(self, client: Any) -> None:
        csrf_token = self._csrf_token(client, "/login")
        response = client.post(
            "/login",
            data={"csrf_token": csrf_token, "email": "example@example.com", "password": "1234", "next": "/club/fmc/"},
            follow_redirects=False,
        )
        self.assertEqual(response.status_code, 302)

    def _create_share_link(self, client: Any, *, share_scope: str) -> str:
        csrf_token = self._csrf_token(client, "/club/fmc/share-links")
        data: dict[str, str] = {
            "csrf_token": csrf_token,
            "label": "Parents",
            "expires_hours": "24",
            "share_scope": share_scope,
        }
        if share_scope == "spreadsheet_group":
            data.update(
                {
                    "allowed_season_id": "29",
                    "allowed_gender": "M",
                    "allowed_age_group": "11-12",
                }
            )

        response = client.post("/club/fmc/share-links", data=data, follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        html = response.data.decode("utf-8")
        match = re.search(r"/club/fmc/share/access/[A-Za-z0-9_-]+", html)
        self.assertIsNotNone(match)
        return match.group(0)

    def _latest_share_link_id(self) -> int:
        connection = connect_test_db(self.db_path)
        try:
            row = connection.execute("SELECT MAX(share_link_id) FROM share_links").fetchone()
            return int(row[0]) if row and row[0] is not None else 1
        finally:
            connection.close()

    def _client_for_role(self, role: str) -> Any:
        client = self.app.test_client()
        if role == "anonymous":
            return client

        self._coach_login(client)
        if role == "coach":
            return client

        scope_by_role = {
            "parent_results": "results_page",
            "parent_spreadsheet_all": "spreadsheet_all",
            "parent_spreadsheet_group": "spreadsheet_group",
        }
        share_path = self._create_share_link(client, share_scope=scope_by_role[role])
        client.get("/club/fmc/logout")
        access_response = client.get(share_path, follow_redirects=False)
        self.assertEqual(access_response.status_code, 302)
        return client

    def _request_case(self, *, client: Any, role: str, case_id: str) -> Any:
        if case_id == "demo_get":
            return client.get("/demo/")
        if case_id == "public_root_get":
            return client.get("/")
        if case_id == "health_get":
            return client.get("/health")
        if case_id == "index_get":
            return client.get("/club/fmc/")
        if case_id == "spreadsheet_get":
            return client.get("/club/fmc/spreadsheet")
        if case_id == "relays_get":
            return client.get("/club/fmc/relays")
        if case_id == "swimmers_get":
            return client.get("/club/fmc/api/v1/athletes")
        if case_id == "swimmer_detail_get":
            return client.get("/club/fmc/api/v1/athletes/1")
        if case_id == "spreadsheet_data_get":
            return client.get("/club/fmc/api/v1/reports/group-times?season_id=29&gender=F&age_group=15-16")
        if case_id == "relays_data_get":
            return client.get("/club/fmc/api/v1/reports/relays?course=Y&gender=F&age_group=15-16&relay_type=200_medley")
        if case_id == "spreadsheet_options_get":
            return client.get("/club/fmc/api/v1/reports/group-times/options")
        if case_id == "national_standards_get":
            return client.get("/club/fmc/api/v1/standards")
        if case_id == "manual_personal_best_post":
            headers = {"Idempotency-Key": __import__("uuid").uuid4().hex}
            if role == "coach":
                headers["X-CSRF-Token"] = self._csrf_token(
                    client, "/club/fmc/team-results/group-sheet"
                )
            return client.post(
                "/club/fmc/api/v1/personal-bests",
                json={},
                headers=headers,
            )
        if case_id == "upload_get":
            return client.get("/club/fmc/upload/")
        if case_id == "upload_post":
            data: dict[str, str] = {}
            if role == "coach":
                data["csrf_token"] = self._csrf_token(client, "/club/fmc/upload/")
            return upload_review(client, data=data, content_type="multipart/form-data", follow_redirects=False)
        if case_id == "import_submit_post":
            headers = {"Idempotency-Key": __import__("uuid").uuid4().hex}
            if role == "coach":
                headers["X-CSRF-Token"] = self._csrf_token(client, "/club/fmc/upload/")
            return client.post(
                "/club/fmc/api/v1/meet-results/submissions",
                data={"files": (__import__("io").BytesIO(self.hy3_path.read_bytes()), self.hy3_path.name)},
                headers=headers,
                follow_redirects=False,
            )
        if case_id == "share_links_get":
            return client.get("/club/fmc/share-links")
        if case_id == "share_links_post":
            data: dict[str, str] = {"label": "Matrix", "expires_hours": "24"}
            if role == "coach":
                data["csrf_token"] = self._csrf_token(client, "/club/fmc/share-links")
            return client.post(
                "/club/fmc/share-links",
                data=data,
                follow_redirects=False,
            )
        if case_id == "share_link_revoke_post":
            if role == "coach":
                self._create_share_link(client, share_scope="results_page")
                share_link_id = self._latest_share_link_id()
                csrf_token = self._csrf_token(client, "/club/fmc/share-links")
                return client.post(
                    f"/club/fmc/share-links/{share_link_id}/revoke",
                    data={"csrf_token": csrf_token},
                    follow_redirects=True,
                )
            return client.post("/club/fmc/share-links/1/revoke", follow_redirects=False)
        if case_id == "login_post":
            if role == "coach":
                return client.post("/login", data={}, follow_redirects=False)
            csrf_token = self._csrf_token(client, "/login")
            return client.post("/login", data={"csrf_token": csrf_token}, follow_redirects=False)
        if case_id == "logout_get":
            return client.get("/club/fmc/logout", follow_redirects=False)
        raise AssertionError(f"Unknown case id: {case_id}")

    def test_auth_matrix_status_codes(self) -> None:
        roles = [
            "anonymous",
            "coach",
            "parent_results",
            "parent_spreadsheet_all",
            "parent_spreadsheet_group",
        ]

        cases = [
            {"id": "demo_get", "expected": dict.fromkeys(roles, 200)},
            {"id": "public_root_get", "expected": {
                "anonymous": 200, "coach": 302, "parent_results": 302,
                "parent_spreadsheet_all": 302, "parent_spreadsheet_group": 302,
            }},
            {
                "id": "health_get",
                "expected": {
                    "anonymous": 200,
                    "coach": 200,
                    "parent_results": 200,
                    "parent_spreadsheet_all": 200,
                    "parent_spreadsheet_group": 200,
                },
            },
            {
                "id": "index_get",
                "expected": {
                    "anonymous": 200,
                    "coach": 200,
                    "parent_results": 200,
                    "parent_spreadsheet_all": 403,
                    "parent_spreadsheet_group": 403,
                },
            },
            {
                "id": "spreadsheet_get",
                "expected": {
                    "anonymous": 302,
                    "coach": 200,
                    "parent_results": 403,
                    "parent_spreadsheet_all": 200,
                    "parent_spreadsheet_group": 200,
                },
            },
            {
                "id": "relays_get",
                "expected": {
                    "anonymous": 302,
                    "coach": 200,
                    "parent_results": 403,
                    "parent_spreadsheet_all": 403,
                    "parent_spreadsheet_group": 403,
                },
            },
            {
                "id": "swimmers_get",
                "expected": {
                    "anonymous": 401,
                    "coach": 200,
                    "parent_results": 200,
                    "parent_spreadsheet_all": 403,
                    "parent_spreadsheet_group": 403,
                },
            },
            {
                "id": "swimmer_detail_get",
                "expected": {
                    "anonymous": 401,
                    "coach": 200,
                    "parent_results": 200,
                    "parent_spreadsheet_all": 403,
                    "parent_spreadsheet_group": 403,
                },
            },
            {
                "id": "spreadsheet_data_get",
                "expected": {
                    "anonymous": 401,
                    "coach": 200,
                    "parent_results": 403,
                    "parent_spreadsheet_all": 200,
                    "parent_spreadsheet_group": 200,
                },
            },
            {
                "id": "relays_data_get",
                "expected": {
                    "anonymous": 401,
                    "coach": 200,
                    "parent_results": 403,
                    "parent_spreadsheet_all": 403,
                    "parent_spreadsheet_group": 403,
                },
            },
            {
                "id": "spreadsheet_options_get",
                "expected": {
                    "anonymous": 401,
                    "coach": 200,
                    "parent_results": 403,
                    "parent_spreadsheet_all": 200,
                    "parent_spreadsheet_group": 200,
                },
            },
            {
                "id": "national_standards_get",
                "expected": {
                    "anonymous": 401,
                    "coach": 200,
                    "parent_results": 200,
                    "parent_spreadsheet_all": 200,
                    "parent_spreadsheet_group": 200,
                },
            },
            {
                "id": "manual_personal_best_post",
                "expected": {
                    "anonymous": 401,
                    "coach": 400,
                    "parent_results": 403,
                    "parent_spreadsheet_all": 403,
                    "parent_spreadsheet_group": 403,
                },
            },
            {
                "id": "upload_get",
                "expected": {
                    "anonymous": 302,
                    "coach": 200,
                    "parent_results": 403,
                    "parent_spreadsheet_all": 403,
                    "parent_spreadsheet_group": 403,
                },
            },
            {
                "id": "upload_post",
                "expected": {
                    "anonymous": 401,
                    "coach": 415,
                    "parent_results": 403,
                    "parent_spreadsheet_all": 403,
                    "parent_spreadsheet_group": 403,
                },
            },
            {
                "id": "import_submit_post",
                "expected": {
                    "anonymous": 401,
                    "coach": 202,
                    "parent_results": 403,
                    "parent_spreadsheet_all": 403,
                    "parent_spreadsheet_group": 403,
                },
            },
            {
                "id": "share_links_get",
                "expected": {
                    "anonymous": 302,
                    "coach": 200,
                    "parent_results": 403,
                    "parent_spreadsheet_all": 403,
                    "parent_spreadsheet_group": 403,
                },
            },
            {
                "id": "share_links_post",
                "expected": {
                    "anonymous": 302,
                    "coach": 303,
                    "parent_results": 403,
                    "parent_spreadsheet_all": 403,
                    "parent_spreadsheet_group": 403,
                },
            },
            {
                "id": "share_link_revoke_post",
                "expected": {
                    "anonymous": 302,
                    "coach": 200,
                    "parent_results": 403,
                    "parent_spreadsheet_all": 403,
                    "parent_spreadsheet_group": 403,
                },
            },
            {
                "id": "login_post",
                "expected": {
                    "anonymous": 200,
                    "coach": 302,
                    "parent_results": 200,
                    "parent_spreadsheet_all": 200,
                    "parent_spreadsheet_group": 200,
                },
            },
            {
                "id": "logout_get",
                "expected": {
                    "anonymous": 302,
                    "coach": 302,
                    "parent_results": 302,
                    "parent_spreadsheet_all": 302,
                    "parent_spreadsheet_group": 302,
                },
            },
        ]

        for role in roles:
            client = self._client_for_role(role)
            for case in cases:
                with self.subTest(role=role, case=case["id"]):
                    response = self._request_case(client=client, role=role, case_id=case["id"])
                    self.assertEqual(response.status_code, case["expected"][role])


    def test_registered_query_family_matrix(self) -> None:
        from swimresults.api.registry import API_PATHS, QUERY_SPECS

        inputs = {
            "swimmer.detail": {"swimmer_id": "1", "include": "history,standards"},
            "group-times.results": {"season": "29:Y", "gender": "F", "age_group": "15-16"},
            "meet.entry-sheet": {"planned_meet_id": "999999"},
            "relay.recommendations": {"course": "Y", "gender": "F", "age_group": "15-16", "relay_type": "200_medley"},
            "import.status": {"import_run_id": "999999"},
        }
        for role, scope in (("parent_results", "results_page"), ("parent_spreadsheet_all", "spreadsheet_all"), ("parent_spreadsheet_group", "spreadsheet_group")):
            client = self._client_for_role(role)
            for spec in QUERY_SPECS.values():
                with self.subTest(role=role, query=spec.name):
                    arguments = dict(inputs.get(spec.name, {}))
                    path = API_PATHS[spec.name]
                    for name in tuple(arguments):
                        marker = f'<int:{name}>'
                        if marker in path:
                            path = path.replace(marker, arguments.pop(name))
                    response = client.get(f"/club/fmc{path}", query_string=arguments)
                    if scope in spec.family_scopes:
                        self.assertEqual(response.status_code, 200)
                    else:
                        self.assertEqual(response.status_code, 403)


if __name__ == "__main__":
    unittest.main()
