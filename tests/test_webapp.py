from swimresults.shared.ages import age_day
from swimresults.shared.time_utils import age_on_date
from tests._submission_helpers import reprocess_submission
from tests._submission_helpers import save_meet_form
from tests._submission_helpers import confirm_review, upload_review

from tests._query_helpers import response_data
import os
import io
import json
import sqlite3
import re
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from urllib.robotparser import RobotFileParser
from zipfile import ZipFile

from bs4 import BeautifulSoup
from tests._test_data import (
    MeetReference,
    SwimResult,
    Swimmer,
    connect_test_db,
    init_db,
    replace_swimmer_results,
    upsert_swimmers,
)
from openpyxl import load_workbook
from swimresults.shared.constants import AGE_GROUPS
from swimresults.shared.standard_tables import ACHIEVEMENT_COLORS
from werkzeug.security import generate_password_hash

from tests._test_auth_helpers import insert_coach_account, write_admin_login_file

os.environ.setdefault("SWIMRESULTS_LOCAL_DEV", "1")

_TEST_COACH_PASSWORD = "1234"
_TEST_COACH_PASSWORD_HASH = generate_password_hash(_TEST_COACH_PASSWORD)

from swimresults.runtime.factory import create_app
from swimresults.platform.club_namespace import install_club_namespace
from swimresults.results.exports.service import build_export_sheets
from swimresults.results.groups.service import build_spreadsheet_payload
from swimresults.results.standards.service import classify_illinois_qualifiers, classify_standard, spreadsheet_cell_payload, spreadsheet_cut_rows
from swimresults.athletes.rosters.service import archive_swimmer, current_season_defaults, current_season_id
from swimresults.athletes.service import fetch_swimmer_detail, fetch_swimmer_summaries


def build_c1_line(team_code: str = "FMC ") -> str:
    chars = [" "] * 130
    chars[0:2] = list("C1")
    chars[2:6] = list(team_code[:4].ljust(4))
    return "".join(chars)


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
    return "".join(chars)


def build_hy3_fixture(**d1_kwargs: object) -> str:
    team_code = str(d1_kwargs.pop("team_code", "FMC"))
    return build_c1_line(team_code) + "\n" + build_d1_line(**d1_kwargs)  # type: ignore[arg-type]


def build_b1_line(
    *,
    name: str = "HY3 Test Meet",
    venue: str = "Test Pool",
    start_date: str = "09062026",
    end_date: str = "09062026",
) -> str:
    chars = [" "] * 130
    chars[0:2] = list("B1")
    chars[2:47] = list(name[:45].ljust(45))
    chars[47:92] = list(venue[:45].ljust(45))
    chars[92:100] = list(start_date[:8].ljust(8))
    chars[100:108] = list(end_date[:8].ljust(8))
    return "".join(chars)


def build_e1_line(*, member_number: str, distance: int = 100, stroke: str = "A") -> str:
    chars = [" "] * 130
    chars[0:2] = list("E1")
    chars[3:8] = list(member_number[:5].ljust(5))
    chars[15:21] = list(str(distance).rjust(6))
    chars[21:22] = list(stroke[:1])
    return "".join(chars)


def build_e2_line(*, course: str = "Y", time_seconds: float = 60.0, round_letter: str = "F") -> str:
    chars = [" "] * 130
    chars[0:2] = list("E2")
    chars[2:3] = list(round_letter[:1])
    chars[3:11] = list(f"{time_seconds:.2f}".rjust(8))
    chars[11:12] = list(course[:1])
    return "".join(chars)


def build_result_swimmer_lines(
    *,
    team_code: str,
    member_number: str,
    last_name: str,
    first_name: str,
    course: str = "Y",
    time_seconds: float = 60.0,
    usaswimming_id: str = "",
    gender: str = "F",
) -> list[str]:
    return [
        build_c1_line(team_code),
        build_d1_line(
            source_member_number=member_number,
            last_name=last_name,
            first_name=first_name,
            preferred_name="",
            usaswimming_id=usaswimming_id,
            gender=gender,
        ),
        build_e1_line(member_number=member_number),
        build_e2_line(course=course, time_seconds=time_seconds),
    ]


class WebAppTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "webapp.sqlite"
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

        from swimresults.platform.database import connect_results_db as _connect

        _connect(self.db_path).close()
        for slug in ("fmc", "rise"):
            insert_coach_account(
                self.db_path,
                email="example@example.com",
                password_hash=_TEST_COACH_PASSWORD_HASH,
                club_slug=slug,
                is_active=1,
            )
        self._configure_roster(season_id=29, course_type="long", swimmer_ids=(1,))

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def _csrf_token(self, client: Any, path: str) -> str:
        response = client.get(path)
        self.assertEqual(response.status_code, 200)
        html = response.data.decode("utf-8")
        match = re.search(r'name="csrf_token" value="([^"]+)"', html)
        if match is None:
            match = re.search(r'<meta name="swimresults-csrf-token" content="([^"]+)"', html)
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

    def _coach_login_custom(self, client: Any, *, club_slug: str, email: str, password: str) -> None:
        csrf_token = self._csrf_token(client, "/login")
        response = client.post(
            "/login",
            data={"csrf_token": csrf_token, "email": email, "password": password, "next": f"/club/{club_slug}/"},
            follow_redirects=False,
        )
        self.assertEqual(response.status_code, 302)

    def _configure_roster(
        self,
        *,
        season_id: int | None = None,
        course_type: str | None = None,
        swimmer_ids: tuple[int, ...] = (),
    ) -> None:
        defaults = current_season_defaults()
        selected_season_id = int(season_id if season_id is not None else defaults["season_id"])
        selected_course_type = str(course_type or defaults["course_type"])
        connection = connect_test_db(self.db_path)
        connection.row_factory = sqlite3.Row
        connection.execute(
            """
            INSERT OR IGNORE INTO team_rosters (
                name, roster_kind, season_id, course_type, owner_only,
                created_at, created_by, updated_at, updated_by
            ) VALUES (?, 'seasonal', ?, ?, 0, '2026-08-10', 'test', '2026-08-10', 'test')
            """,
            (
                f"{1996 + selected_season_id}-{1997 + selected_season_id} {'Short' if selected_course_type == 'short' else 'Long'} Course",
                selected_season_id,
                selected_course_type,
            ),
        )
        roster_id = connection.execute(
            """
            SELECT team_roster_id
            FROM team_rosters
            WHERE season_id = ? AND course_type = ?
            """,
            (selected_season_id, selected_course_type),
        ).fetchone()[0]
        for swimmer_id in swimmer_ids:
            row = connection.execute(
                "SELECT swimmer_age FROM swimmers WHERE swimmer_id = ?",
                (swimmer_id,),
            ).fetchone()
            eligibility_age = row[0] if row is not None else None
            connection.execute(
                """
                INSERT OR IGNORE INTO team_roster_members (
                    team_roster_id, swimmer_id, eligibility_age,
                    added_at, added_by, updated_at, updated_by
                ) VALUES (?, ?, ?, '2026-08-10', 'test', '2026-08-10', 'test')
                """,
                (roster_id, swimmer_id, eligibility_age),
            )
        from swimresults.athletes.profiles.ages.service import recalculate_season_assignments
        for swimmer_id in swimmer_ids:
            evidence = connection.execute("SELECT swimmer_age FROM swimmers WHERE swimmer_id=?", (swimmer_id,)).fetchone()
            recalculate_season_assignments(connection, swimmer_id, roster_id=roster_id, actor="test fixture",
                                          reason="Establish the fixture's explicit seasonal assignment", legacy_age=evidence[0])
        connection.commit()
        connection.close()

    def _add_roster_members(
        self,
        connection: sqlite3.Connection,
        swimmer_ids: tuple[int, ...],
        *,
        season_id: int = 29,
        course_type: str = "long",
    ) -> None:
        roster_id = connection.execute(
            """
            SELECT team_roster_id
            FROM team_rosters
            WHERE roster_kind = 'seasonal' AND season_id = ? AND course_type = ?
            """,
            (season_id, course_type),
        ).fetchone()[0]
        for swimmer_id in swimmer_ids:
            row = connection.execute(
                "SELECT swimmer_age FROM swimmers WHERE swimmer_id = ?",
                (swimmer_id,),
            ).fetchone()
            connection.execute(
                """
                INSERT OR IGNORE INTO team_roster_members (
                    team_roster_id, swimmer_id, eligibility_age,
                    added_at, added_by, updated_at, updated_by
                ) VALUES (?, ?, ?, '2026-08-10', 'test', '2026-08-10', 'test')
                """,
                (roster_id, swimmer_id, row[0] if row is not None else None),
            )
        connection.commit()

    def test_login_rejects_missing_csrf_token(self) -> None:
        app = create_app(self.db_path)
        client = app.test_client()

        response = client.post(
            "/login",
            data={"email": "example@example.com", "password": "1234"},
            follow_redirects=False,
        )

        self.assertEqual(response.status_code, 400)

    def test_auth_errors_preserve_email_and_explain_club_context(self) -> None:
        app = create_app(self.db_path)
        client = app.test_client()
        csrf_token = self._csrf_token(client, "/login")

        response = client.post(
            "/login",
            data={"csrf_token": csrf_token, "email": "Coach@Example.com", "password": "wrong"},
        )
        soup = BeautifulSoup(response.data, "html.parser")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(soup.select_one("h1").get_text(strip=True), "Sign in")
        self.assertEqual(soup.select_one('input[name="email"]')["value"], "coach@example.com")
        self.assertIsNotNone(soup.select_one('[role="alert"][data-focus-on-load]'))
        password_toggle = soup.select_one(".login-password-field .password-toggle")
        self.assertIsNotNone(password_toggle)
        self.assertEqual(len(password_toggle.select("svg")), 2)
        self.assertEqual(
            [link.get_text(strip=True) for link in soup.select(".login-footer a")],
            ["Sign up"],
        )
        self.assertNotIn(b"Change club", response.data)
        self.assertIn(b"Forgot password", response.data)

        signup = client.get("/club/fmc/signup")
        self.assertIn(b"@fmcaquatic.com", signup.data)
        self.assertNotIn(b"@riseaquaticclub.com", signup.data)
        signup_soup = BeautifulSoup(signup.data, "html.parser")
        self.assertEqual(len(signup_soup.select(".registration-form .password-toggle")), 2)
        self.assertIsNotNone(signup_soup.select_one('input[name="confirm_password"][type="password"]'))
        self.assertIn(b"Choose another club", signup.data)

    def test_audit_log_uses_trusted_forwarded_client_ip(self) -> None:
        app = create_app(self.db_path)
        app.config["TRUST_PROXY_HEADERS"] = "1"
        client = app.test_client()
        csrf_token = self._csrf_token(client, "/login")

        response = client.post(
            "/login",
            data={"csrf_token": csrf_token, "email": "example@example.com", "password": "1234", "next": "/club/fmc/"},
            headers={"X-Forwarded-For": "203.0.113.9, 198.51.100.25"},
            follow_redirects=False,
        )

        self.assertEqual(response.status_code, 302)
        connection = connect_test_db(self.db_path)
        try:
            ip_address = connection.execute(
                "SELECT ip_address FROM audit_logs WHERE action = 'auth.coach_login' ORDER BY audit_log_id DESC LIMIT 1"
            ).fetchone()[0]
        finally:
            connection.close()
        self.assertEqual(ip_address, "198.51.100.25")

    def test_login_rate_limit_blocks_after_ten_attempts(self) -> None:
        app = create_app(self.db_path)
        client = app.test_client()
        csrf_token = self._csrf_token(client, "/login")

        responses = [
            client.post(
                "/login",
                data={"csrf_token": csrf_token, "email": "example@example.com", "password": "wrong"},
                follow_redirects=False,
            )
            for _ in range(11)
        ]

        self.assertEqual(responses[0].status_code, 200)
        self.assertEqual(responses[-1].status_code, 429)

    def test_auth_routes_reject_malformed_json_without_crashing(self) -> None:
        app = create_app(self.db_path)
        client = app.test_client()

        for path in ("/login", "/club/fmc/signup", "/admin/login"):
            with self.subTest(path=path):
                response = client.post(path, json=["unexpected"])
                self.assertEqual(response.status_code, 400)

    def test_signup_rate_limit_and_auth_field_bounds(self) -> None:
        app = create_app(self.db_path)
        client = app.test_client()
        csrf_token = self._csrf_token(client, "/club/fmc/signup")

        responses = [
            client.post(
                "/club/fmc/signup",
                data={
                    "csrf_token": csrf_token,
                    "email": "invalid",
                    "password": "LongPassword123",
                    "confirm_password": "LongPassword123",
                },
            )
            for _ in range(6)
        ]
        self.assertEqual(responses[0].status_code, 200)
        self.assertEqual(responses[-1].status_code, 429)

        second_app = create_app(self.db_path)
        second_client = second_app.test_client()
        signup_csrf = self._csrf_token(second_client, "/club/fmc/signup")
        oversized_signup = second_client.post(
            "/club/fmc/signup",
            data={
                "csrf_token": signup_csrf,
                "email": "bounded@fmcaquatic.com",
                "password": "x" * 129,
                "confirm_password": "x" * 129,
            },
        )
        self.assertEqual(oversized_signup.status_code, 200)
        self.assertIn(b"128 characters or fewer", oversized_signup.data)

        login_csrf = self._csrf_token(second_client, "/login")
        oversized_login = second_client.post(
            "/login",
            data={
                "csrf_token": login_csrf,
                "email": "example@example.com",
                "password": "x" * 129,
            },
        )
        self.assertEqual(oversized_login.status_code, 200)
        self.assertIn(b"Invalid coach credentials", oversized_login.data)

    def test_email_verification_rate_limit_blocks_random_token_scans(self) -> None:
        app = create_app(self.db_path)
        client = app.test_client()

        responses = [client.get(f"/club/fmc/verify-email/invalid-{index}") for index in range(31)]

        self.assertEqual(responses[0].status_code, 403)
        self.assertEqual(responses[-1].status_code, 429)

    def test_fetch_swimmer_summaries_returns_ready_and_empty_swimmers(self) -> None:
        connection = connect_test_db(self.db_path)
        connection.row_factory = sqlite3.Row
        upsert_swimmers(
            connection,
            [
                Swimmer(
                    swimmer_id=3,
                    name="Empty Profile",
                    gender="F",
                    hometown="Naperville, IL",
                    roster_page=1,
                    roster_url="https://example.com/roster",
                    swimmer_url="https://example.com/swimmer/3",
                ),
            ],
            synced_at="2026-03-28T12:00:00+00:00",
        )
        self._add_roster_members(connection, (3,))
        swimmers = fetch_swimmer_summaries(connection)
        connection.close()
        self.assertEqual([swimmer["name"] for swimmer in swimmers], ["Alice Example", "Empty Profile"])
        self.assertEqual(swimmers[0]["age_group"], "15-16")
        self.assertEqual(swimmers[1]["status"], "empty")
        self.assertEqual(swimmers[1]["event_count"], 0)

    def test_fetch_swimmer_summaries_filters_gender_and_age_group(self) -> None:
        connection = connect_test_db(self.db_path)
        connection.row_factory = sqlite3.Row
        swimmers = fetch_swimmer_summaries(connection, gender="F", age_group="15-16")
        no_matches = fetch_swimmer_summaries(connection, gender="M", age_group="15-16")
        connection.close()
        self.assertEqual(len(swimmers), 1)
        self.assertEqual(swimmers[0]["name"], "Alice Example")
        self.assertEqual(no_matches, [])

    def test_over_18_swimmers_are_kept_and_filterable(self) -> None:
        connection = connect_test_db(self.db_path)
        connection.row_factory = sqlite3.Row
        connection.execute(
            """
            INSERT INTO swimmers (
                swimmer_id, name, gender, hometown, swimmer_age, roster_page,
                roster_url, swimmer_url, last_seen_at, last_synced_at, last_error,
                usaswimming_id
            ) VALUES (30, 'College Swimmer', 'F', NULL, 19, 0, '', '',
                      '2026-08-09', NULL, NULL, 'COLLEGE1234567')
            """
        )
        connection.execute(
            """
            INSERT INTO swimmer_identity_profiles (
                swimmer_id, first_name, last_name, preferred_name, birth_date, updated_at
            ) VALUES (30, 'College', 'Swimmer', '', '2007-01-01', '2026-08-09')
            """
        )
        self._add_roster_members(connection, (30,))
        connection.commit()

        swimmers = fetch_swimmer_summaries(connection, age_group=">18")
        connection.close()
        self.assertEqual([row["name"] for row in swimmers], ["College Swimmer"])
        self.assertEqual(swimmers[0]["age_group"], ">18")

        app = create_app(self.db_path)
        client = app.test_client()
        self._coach_login(client)
        options = response_data(client.get("/club/fmc/api/v1/reports/group-times/options"))
        self.assertIn(">18", options["age_groups"])

    def test_swimmer_and_spreadsheet_apis_accept_repeated_age_groups(self) -> None:
        app = create_app(self.db_path)
        client = app.test_client()
        self._coach_login(client)

        swimmers_response = client.get(
            "/club/fmc/api/v1/athletes?gender=F&age_group=15-16&age_group=17-18"
        )
        self.assertEqual(swimmers_response.status_code, 200)
        self.assertEqual(
            [row["name"] for row in response_data(swimmers_response)["swimmers"]],
            ["Alice Example"],
        )

        spreadsheet_response = client.get(
            "/club/fmc/api/v1/reports/group-times?season_id=29&gender=F&age_group=15-16&age_group=17-18&course=Y"
        )
        self.assertEqual(spreadsheet_response.status_code, 200)
        payload = response_data(spreadsheet_response)
        self.assertEqual(payload["filters"]["age_groups"], ["15-16", "17-18"])
        self.assertEqual([row["name"] for row in payload["athletes"]], ["Alice Example"])

    def test_individual_times_and_spreadsheet_fall_back_to_latest_roster(self) -> None:
        connection = connect_test_db(self.db_path)
        upsert_swimmers(
            connection,
            [
                Swimmer(
                    swimmer_id=3,
                    name="Historical Nonmember",
                    gender="F",
                    hometown="Naperville, IL",
                    roster_page=1,
                    roster_url="https://example.com/roster",
                    swimmer_url="https://example.com/swimmer/3",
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
                    meet_id=30,
                    meet_name="Historical Invite",
                    meet_date="2026-04-02",
                    meet_url="https://example.com/results/30",
                    source_url="https://example.com/api",
                )
            ],
            results=[
                SwimResult(
                    swimmer_id=3,
                    meet_id=30,
                    meet_name="Historical Invite",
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
                    round_name="Finals",
                    time_text="53.00",
                    time_seconds=53.0,
                    place_text="1",
                    improvement_text=None,
                    flags="PB",
                    result_url="https://example.com/results/30/time/1",
                    source_url="https://example.com/api",
                ),
            ],
            synced_at="2026-04-02T12:00:00+00:00",
        )
        short_roster_id = connection.execute(
            """
            SELECT team_roster_id
            FROM team_rosters
            WHERE roster_kind = 'seasonal' AND season_id = 29 AND course_type = 'short'
            """
        ).fetchone()[0]
        connection.execute(
            """
            DELETE FROM team_roster_members
            WHERE team_roster_id = ? AND swimmer_id = 3
            """,
            (short_roster_id,),
        )
        connection.commit()
        connection.close()

        app = create_app(self.db_path)
        client = app.test_client()
        self._coach_login(client)

        swimmers = response_data(client.get("/club/fmc/api/v1/athletes"))["swimmers"]
        self.assertEqual([row["name"] for row in swimmers], ["Alice Example"])
        spreadsheet = response_data(client.get(
            "/club/fmc/api/v1/reports/group-times?season_id=29&gender=F&age_group=15-16&course=Y"
        ))
        self.assertEqual([row["name"] for row in spreadsheet["athletes"]], ["Alice Example"])

    def test_fetch_swimmer_detail_returns_standard_classification(self) -> None:
        connection = connect_test_db(self.db_path)
        connection.row_factory = sqlite3.Row
        upsert_swimmers(
            connection,
            [
                Swimmer(
                    swimmer_id=3,
                    name="Empty Profile",
                    gender="F",
                    hometown="Naperville, IL",
                    roster_page=1,
                    roster_url="https://example.com/roster",
                    swimmer_url="https://example.com/swimmer/3",
                ),
            ],
            synced_at="2026-03-28T12:00:00+00:00",
        )
        self._add_roster_members(connection, (3,))
        connection.execute(
            """
            INSERT INTO swimmer_meets (swimmer_id, meet_id, meet_name, meet_date, meet_url, source_url)
            VALUES (1, 11, 'Earlier Invite', '2025-03-18', '', 'earlier')
            """
        )
        connection.execute(
            """
            INSERT INTO results (
                swimmer_id, meet_id, season_id, swimmer_age, event_age, event_id,
                event_name, event_course, event_distance, event_stroke, num_legs,
                round_name, time_text, time_seconds, place_text, improvement_text,
                flags, result_url, source_url
            ) VALUES (1, 11, 28, 14, '13-14', '1|100|Y|1', '100 Y Free', 'Y',
                      100, '1', 1, 'FIN', '51.00', 51.0, '1', NULL, NULL, '', 'earlier')
            """
        )
        connection.execute(
            """
            INSERT INTO results (
                swimmer_id, meet_id, season_id, swimmer_age, event_age, event_id,
                event_name, event_course, event_distance, event_stroke, num_legs,
                round_name, time_text, time_seconds, place_text, improvement_text,
                flags, result_url, source_url
            ) VALUES (1, 11, 28, 14, '13-14', '1|50|Y|1', '50 Y Free', 'Y',
                      50, '1', 1, 'FIN', '1.00', 1.0, NULL, NULL, 'DQ', 'dq', 'earlier')
            """
        )
        connection.commit()
        detail = fetch_swimmer_detail(connection, 1)
        pb_detail = fetch_swimmer_detail(connection, 1, pb_only=True)
        scoped_detail = fetch_swimmer_detail(connection, 1, season_key="29:short", pb_only=True)
        meet_detail = fetch_swimmer_detail(connection, 1, season_key="29:short", meet_ids=(10,))
        empty_detail = fetch_swimmer_detail(connection, 3)
        hidden = fetch_swimmer_detail(connection, 2)
        connection.close()
        assert detail is not None
        assert pb_detail is not None
        assert empty_detail is not None
        self.assertEqual(detail["swimmer"]["status"], "ready")
        self.assertEqual(detail["swimmer"]["age_group"], "15-16")
        assert scoped_detail is not None
        assert meet_detail is not None
        self.assertEqual(len(detail["results"]), 3)
        self.assertEqual(len(pb_detail["results"]), 2)
        self.assertEqual(empty_detail["swimmer"]["status"], "empty")
        self.assertEqual(empty_detail["results"], [])
        free_result = next(result for result in detail["results"] if result["event_name"] == "100 Y Free")
        self.assertEqual(free_result["standard_label"], "AAA")
        self.assertEqual(free_result["standard_class"], "standard-aaa")
        self.assertEqual({result["event_name"] for result in pb_detail["results"]}, {"100 Y Free", "100 Y Back"})
        lifetime_free = next(result for result in pb_detail["results"] if result["event_name"] == "100 Y Free")
        self.assertEqual(lifetime_free["time_seconds"], 51.0)
        self.assertIsNone(lifetime_free["flags"])
        scoped_free = next(result for result in scoped_detail["results"] if result["event_name"] == "100 Y Free")
        self.assertEqual(scoped_free["time_seconds"], 52.1)
        self.assertEqual([meet["meet_id"] for meet in scoped_detail["available_meets"]], [10])
        self.assertEqual({result["meet_id"] for result in meet_detail["results"]}, {10})
        self.assertIsNone(hidden)

    def test_detail_meet_filter_has_empty_state_and_excludes_dq_only_options(self) -> None:
        connection = connect_test_db(self.db_path)
        connection.row_factory = sqlite3.Row
        connection.execute(
            "INSERT INTO swimmer_meets "
            "(swimmer_id, meet_id, meet_name, meet_date, meet_url, source_url) "
            "VALUES (1, 88, 'DQ Only Meet', '2026-03-19', '', 'dq-only')"
        )
        connection.execute(
            "INSERT INTO results "
            "(swimmer_id, meet_id, season_id, event_id, event_name, event_course, "
            "event_distance, event_stroke, num_legs, time_text, time_seconds, flags, source_url) "
            "VALUES (1, 88, 29, '1|50|Y|1', '50 Y Free', 'Y', 50, '1', 1, "
            "'24.00', 24.0, 'DQ', 'dq-only')"
        )
        connection.commit()
        detail = fetch_swimmer_detail(connection, 1)
        stale = fetch_swimmer_detail(connection, 1, meet_ids=(999999,))
        self.assertNotIn(88, [meet["meet_id"] for meet in detail["available_meets"]])
        self.assertIsNotNone(stale)
        self.assertEqual(stale["swimmer"]["result_count"], 0)
        self.assertEqual(stale["results"], [])
        connection.close()

        client = create_app(self.db_path).test_client()
        self._coach_login(client)
        response = client.get("/club/fmc/api/v1/athletes/1?meet_id=999999")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["data"]["results"], [])

    def test_date_based_course_seasons_keep_summer_scy_out_of_group_times(self) -> None:
        connection = connect_test_db(self.db_path)
        connection.row_factory = sqlite3.Row
        connection.execute(
            """
            INSERT INTO swimmer_meets (
                swimmer_id, meet_id, meet_name, meet_date, meet_url, source_url
            ) VALUES (1, 12, 'Summer Yards Invite', '2026-06-15', '', 'summer-yards')
            """
        )
        connection.execute(
            """
            INSERT INTO results (
                swimmer_id, meet_id, season_id, swimmer_age, event_age, event_id,
                event_name, event_course, event_distance, event_stroke, num_legs,
                round_name, time_text, time_seconds, place_text, improvement_text,
                flags, result_url, source_url
            ) VALUES (
                1, 12, 29, 15, '15-16', '1|50|Y|1',
                '50 Y Free', 'Y', 50, '1', 1,
                'FIN', '24.50', 24.5, '2', NULL,
                NULL, '', 'summer-yards'
            )
            """
        )
        connection.commit()

        all_detail = fetch_swimmer_detail(connection, 1)
        short_detail = fetch_swimmer_detail(connection, 1, season_key="29:short")
        long_detail = fetch_swimmer_detail(connection, 1, season_key="29:long")
        spreadsheet = build_spreadsheet_payload(
            connection,
            season_id="29",
            gender="F",
            age_group="15-16",
            course="Y",
        )
        export_sheets = build_export_sheets(connection, season_id=29, course_code="Y")
        connection.close()

        assert all_detail is not None
        assert short_detail is not None
        assert long_detail is not None
        self.assertEqual({result["meet_id"] for result in all_detail["results"]}, {10, 12})
        self.assertEqual({result["meet_id"] for result in short_detail["results"]}, {10})
        self.assertEqual({result["meet_id"] for result in long_detail["results"]}, {12})
        season_values = [
            row["value"]
            for row in all_detail["available_season_options"]
            if row["season_id"] == 29
        ]
        self.assertEqual(season_values, ["29:long", "29:short"])
        self.assertNotIn(
            12,
            {
                meet.get("meet_id")
                for athlete in spreadsheet["athletes"]
                for meet in athlete["meets"]
            },
        )
        self.assertNotIn(
            12,
            {
                meet.get("meet_id")
                for sheet in export_sheets
                for athlete in sheet["athletes"]
                for meet in athlete["meets"]
            },
        )

    def test_swimmer_profile_lists_only_course_seasons_with_results_or_membership(self) -> None:
        self._configure_roster(season_id=30, course_type="short", swimmer_ids=(1,))
        connection = connect_test_db(self.db_path)
        connection.row_factory = sqlite3.Row
        detail = fetch_swimmer_detail(connection, 1, roster_key="30:short")
        connection.close()

        assert detail is not None
        self.assertEqual(
            [option["value"] for option in detail["available_season_options"]],
            ["30:short", "29:long", "29:short"],
        )
        self.assertNotIn("30:long", {option["value"] for option in detail["available_season_options"]})

        app = create_app(self.db_path)
        client = app.test_client()
        self._coach_login(client)
        csrf_token = self._csrf_token(client, "/club/fmc/meets")
        response = save_meet_form(client,
            data={
                "csrf_token": csrf_token,
                "name": "Planned Summer Yards",
                "start_date": "2026-06-20",
                "course": "Y",
                "status": "draft",
            },
        )
        self.assertEqual(response.status_code, 201)
        meets_page = client.get("/club/fmc/meets")
        meets_soup = BeautifulSoup(meets_page.data, "html.parser")
        meets_payload = json.loads(meets_soup.select_one("#planned-meets-list-data").string)
        summer_meet = next(meet for meet in meets_payload if meet["name"] == "Planned Summer Yards")
        self.assertEqual(summer_meet["course"], "Y")
        self.assertEqual(summer_meet["course_type"], "long")
        season_values = [option.get("value") for option in meets_soup.select("#meet-season-filter option")]
        self.assertLess(season_values.index("29:long"), season_values.index("29:short"))

    def test_build_spreadsheet_payload(self) -> None:
        connection = connect_test_db(self.db_path)
        connection.row_factory = sqlite3.Row
        payload = build_spreadsheet_payload(connection, season_id="29", gender="F", age_group="15-16")
        connection.close()
        self.assertEqual(payload["filters"]["season_label"], "2025-2026 Short Course")
        self.assertIn("100 FR", payload["columns"])
        self.assertEqual(payload["standard_rows"][0]["label"], "B")
        self.assertEqual(len(payload["athletes"]), 1)
        self.assertEqual(payload["athletes"][0]["name"], "Alice Example")
        self.assertEqual(payload["athletes"][0]["previous_best"], {})
        self.assertEqual(payload["athletes"][0]["meets"][0]["cells"]["100 FR"]["time_text"], "52.10")
        self.assertEqual(payload["athletes"][0]["meets"][0]["cells"]["100 FR"]["round_name"], "Prelims")
        self.assertEqual(
            [row["label"] for row in payload["top_cut_rows"]],
            [
                "Regionals 15-18",
                "Championships 15-18",
            ],
        )
        self.assertEqual({row["season"] for row in payload["top_cut_rows"]}, {"Winter"})
        self.assertEqual(len(payload["athletes"][0]["meets"]), 1)
        self.assertTrue(payload["athletes"][0]["meets"][0]["participated"])

    def test_group_times_all_genders_keeps_each_swimmers_standards_and_exports(self) -> None:
        connection = connect_test_db(self.db_path)
        connection.execute("UPDATE swimmers SET swimmer_age=15, last_error=NULL WHERE swimmer_id=2")
        connection.execute("INSERT INTO swimmer_meets (swimmer_id,meet_id,meet_name,meet_date,meet_url,source_url) VALUES (2,12,'Male Meet','2026-03-20','','male-fixture')")
        connection.execute("""
            INSERT INTO results (swimmer_id,meet_id,season_id,swimmer_age,event_age,
                event_id,event_name,event_course,event_distance,event_stroke,num_legs,
                round_name,time_text,time_seconds,source_url)
            SELECT 2,12,season_id,15,event_age,event_id,event_name,event_course,
                event_distance,event_stroke,num_legs,'FIN','1:03.00',63.0,'male-fixture'
            FROM results WHERE swimmer_id=1 AND event_stroke='1' LIMIT 1
        """)
        connection.commit()
        connection.close()
        self._configure_roster(season_id=29, course_type="short", swimmer_ids=(1, 2))
        app = create_app(self.db_path)
        client = app.test_client()
        self._coach_login(client)
        payloads = {}
        for gender in ("", "M", "F"):
            response = client.get(f"/club/fmc/api/v1/reports/group-times?season=29:Y&age_group=15-16&gender={gender}")
            self.assertEqual(response.status_code, 200)
            payloads[gender] = response.get_json()["data"]
        combined = payloads[""]
        self.assertEqual(combined["filters"]["gender"], "")
        self.assertEqual([(row["swimmer_id"], row["gender"]) for row in combined["athletes"]], [(1, "F"), (2, "M")])
        for gender, label in (("M", "Male"), ("F", "Female")):
            single = payloads[gender]
            athlete = next(row for row in combined["athletes"] if row["gender"] == gender)
            self.assertEqual(athlete["previous_best"], single["athletes"][0]["previous_best"])
            self.assertEqual(
                [meet for meet in athlete["meets"] if meet["participated"]],
                [meet for meet in single["athletes"][0]["meets"] if meet["participated"]],
            )
            self.assertEqual(next(row for row in combined["standard_rows"] if row["label"] == f"B · {label}")["cells"], single["standard_rows"][0]["cells"])
        token = self._csrf_token(client, "/club/fmc/team-results/group-sheet")
        exported = client.post("/club/fmc/spreadsheet/export/results/csv", data={"csrf_token": token, "season_id": "29", "course": "Y", "gender": "", "age_group": "15-16"})
        self.assertEqual(exported.status_code, 200)
        for expected in ("Alice Example", "Ben Sample", "B · Male", "B · Female", "52.10", "1:03.00"):
            self.assertIn(expected, exported.data.decode("utf-8-sig"))

    def test_previous_best_uses_actual_course_across_calendar_course_seasons(self) -> None:
        self._configure_roster(season_id=28, course_type="long", swimmer_ids=(1,))
        connection = connect_test_db(self.db_path)
        connection.row_factory = sqlite3.Row
        connection.executemany(
            """
            INSERT INTO swimmer_meets (swimmer_id, meet_id, meet_name, meet_date, meet_url, source_url)
            VALUES (1, ?, ?, ?, '', ?)
            """,
            [
                (8, "Older Season", "2024-03-01", "older"),
                (9, "Previous Season", "2025-03-01", "previous"),
                (7, "Previous Summer Yards", "2025-07-17", "previous-summer-yards"),
                (11, "Previous LCM", "2025-06-01", "previous-lcm"),
            ],
        )
        result_sql = """
            INSERT INTO results (
                swimmer_id, meet_id, season_id, swimmer_age, event_age, event_id, event_name,
                event_course, event_distance, event_stroke, num_legs, round_name, time_text,
                time_seconds, place_text, improvement_text, flags, result_url, source_url
            ) VALUES (1, ?, ?, 15, '15-16', ?, ?, ?, ?, ?, 1, ?, ?, ?, '', NULL, NULL, ?, ?)
        """
        connection.executemany(
            result_sql,
            [
                (8, 27, "1|100|Y|1", "100 Y Free", "Y", 100, "1", "FIN", "51.00", 51.0, "older-fr", "older"),
                (8, 27, "2|100|Y|1", "100 Y Back", "Y", 100, "2", "FIN", "56.00", 56.0, "older-bk", "older"),
                (9, 28, "1|100|Y|1", "100 Y Free", "Y", 100, "1", "PRE", "54.00", 54.0, "previous-pre", "previous"),
                (9, 28, "1|100|Y|1b", "100 Y Free", "Y", 100, "1", "FIN", "53.00", 53.0, "previous-fin", "previous"),
                (7, 28, "1|100|Y|1c", "100 Y Free", "Y", 100, "1", "FIN", "52.00", 52.0, "previous-summer-yards", "previous-summer-yards"),
                (11, 28, "1|100|L|1", "100 L Free", "L", 100, "1", "FIN", "50.00", 50.0, "previous-lcm", "previous-lcm"),
            ],
        )
        connection.commit()

        payload = build_spreadsheet_payload(connection, season_id="29", gender="F", age_group="15-16", course="Y")
        alice = payload["athletes"][0]
        connection.close()

        self.assertEqual(payload["filters"]["previous_season_id"], 28)
        self.assertEqual(payload["filters"]["previous_season_label"], "2024-2025 Short Course")
        self.assertEqual(alice["previous_best"]["100 FR"]["time_text"], "52.00")
        self.assertEqual(alice["previous_best"]["100 FR"]["round_name"], "Finals")
        self.assertEqual(alice["previous_best"]["100 FR"]["meet_name"], "Previous Summer Yards")
        self.assertEqual(alice["previous_best"]["100 FR"]["meet_date"], "2025-07-17")
        self.assertEqual(alice["previous_best"]["100 FR"]["standards_basis"], {"kind": "current_comparison"})
        self.assertNotIn("100 BK", alice["previous_best"])

    def test_manual_previous_best_carries_forward_and_official_swim_replaces_it(self) -> None:
        self._configure_roster(season_id=28, course_type="short", swimmer_ids=(1,))
        self._configure_roster(season_id=29, course_type="short", swimmer_ids=(1,))
        self._configure_roster(season_id=30, course_type="short", swimmer_ids=(1,))
        app = create_app(self.db_path)
        client = app.test_client()
        self._coach_login(client)
        csrf_token = self._csrf_token(client, "/club/fmc/team-results/group-sheet")

        missing_csrf = client.post(
            "/club/fmc/api/v1/personal-bests",
            json={
                "season_id": 29,
                "course": "Y",
                "swimmer_id": 1,
                "event": "100 FR",
                "time_text": "50.50",
            },
            headers={"Idempotency-Key": "manual-pb-missing-csrf"},
        )
        self.assertEqual(missing_csrf.status_code, 403)

        older = client.post(
            "/club/fmc/api/v1/personal-bests",
            json={
                "season_id": 28,
                "course": "Y",
                "swimmer_id": 1,
                "event": "100 FR",
                "time_text": "40.00",
            },
            headers={
                "X-CSRF-Token": csrf_token,
                "Idempotency-Key": "manual-pb-older-faster",
            },
        )
        self.assertEqual(older.status_code, 200)
        self.assertEqual(response_data(older)["season_id"], 27)

        response = client.post(
            "/club/fmc/api/v1/personal-bests",
            json={
                "season_id": 29,
                "course": "Y",
                "swimmer_id": 1,
                "event": "100 FR",
                "time_text": "50.50",
            },
            headers={
                "X-CSRF-Token": csrf_token,
                "Idempotency-Key": "manual-pb-carry-forward",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response_data(response)["season_id"], 28)

        edited = client.post(
            "/club/fmc/api/v1/personal-bests",
            json={
                "season_id": 29,
                "course": "Y",
                "swimmer_id": 1,
                "event": "100 FR",
                "time_text": "50.75",
            },
            headers={
                "X-CSRF-Token": csrf_token,
                "Idempotency-Key": "manual-pb-edit-existing",
            },
        )
        self.assertEqual(edited.status_code, 200)
        self.assertEqual(response_data(edited)["time_text"], "50.75")
        replayed = client.post(
            "/club/fmc/api/v1/personal-bests",
            json={
                "season_id": 29,
                "course": "Y",
                "swimmer_id": 1,
                "event": "100 FR",
                "time_text": "50.75",
            },
            headers={
                "X-CSRF-Token": csrf_token,
                "Idempotency-Key": "manual-pb-edit-existing",
            },
        )
        self.assertEqual(replayed.status_code, 200)
        cross_club = client.post(
            "/club/rise/api/v1/personal-bests",
            json={
                "season_id": 29,
                "course": "Y",
                "swimmer_id": 1,
                "event": "100 FR",
                "time_text": "50.75",
            },
            headers={
                "X-CSRF-Token": csrf_token,
                "Idempotency-Key": "manual-pb-cross-club",
            },
        )
        self.assertEqual(cross_club.status_code, 403)

        personal_bests = client.get(
            "/club/fmc/api/v1/athletes/1?pb_only=true"
        )
        self.assertEqual(personal_bests.status_code, 200)
        manual_api_rows = [
            row
            for row in response_data(personal_bests)["results"]
            if row.get("is_manual_pb")
        ]
        self.assertEqual(len(manual_api_rows), 1)
        self.assertEqual(manual_api_rows[0]["origin"], "manual")
        self.assertIsNone(manual_api_rows[0]["meet_id"])
        self.assertFalse(
            {"created_at", "created_by", "updated_at", "updated_by"}
            & set(manual_api_rows[0])
        )
        ordinary_times = client.get("/club/fmc/api/v1/athletes/1")
        self.assertEqual(ordinary_times.status_code, 200)
        self.assertFalse(
            any(
                row.get("is_manual_pb")
                for row in response_data(ordinary_times)["results"]
            )
        )

        connection = connect_test_db(self.db_path)
        connection.row_factory = sqlite3.Row
        sheet = build_spreadsheet_payload(
            connection,
            season_id="30",
            gender="F",
            age_group="15-16",
            course="Y",
        )
        manual = sheet["athletes"][0]["previous_best"]["100 FR"]
        self.assertEqual(manual["time_text"], "50.75")
        self.assertTrue(manual["is_manual_pb"])
        manual_rows = connection.execute(
            """
            SELECT source.club_id, source.swimmer_id, source.meet_id,
                   source.source_url, source.result_url,
                   fact.canonical_meet_id, fact.season_id, fact.event_course,
                   fact.event_distance, fact.event_stroke, fact.time_text,
                   fact.flags, fact.origin
            FROM main.result_sources source
            JOIN main.result_facts fact USING (result_id)
            WHERE fact.origin = 'manual'
            ORDER BY fact.season_id
            """
        ).fetchall()
        self.assertEqual(len(manual_rows), 2)
        self.assertEqual(
            [(row["season_id"], row["time_text"]) for row in manual_rows],
            [(27, "40.00"), (28, "50.75")],
        )
        self.assertTrue(
            all(
                row["swimmer_id"] == 1
                and row["meet_id"] is None
                and row["source_url"] is None
                and row["result_url"] is None
                and row["canonical_meet_id"] is None
                and row["flags"] is None
                for row in manual_rows
            )
        )
        self.assertIsNone(
            connection.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='manual_pb_baselines'"
            ).fetchone()
        )
        rise = connect_test_db(self.db_path, club_slug="rise")
        self.assertEqual(
            rise.execute("SELECT COUNT(*) FROM results WHERE origin='manual'").fetchone()[0],
            0,
        )
        rise.close()

        older_target = build_spreadsheet_payload(
            connection,
            season_id="28",
            gender="F",
            age_group="15-16",
            course="Y",
        )
        self.assertEqual(
            older_target["athletes"][0]["previous_best"]["100 FR"]["time_text"],
            "40.00",
        )
        corrected_target = build_spreadsheet_payload(
            connection,
            season_id="29",
            gender="F",
            age_group="15-16",
            course="Y",
        )
        self.assertEqual(
            corrected_target["athletes"][0]["previous_best"]["100 FR"]["time_text"],
            "50.75",
        )
        export_sheets = build_export_sheets(
            connection, season_id=30, course_code="Y"
        )
        girls_15 = next(
            export_sheet
            for export_sheet in export_sheets
            if export_sheet["title"] == "Girls 15"
        )
        export_alice = next(
            athlete
            for athlete in girls_15["athletes"]
            if athlete["name"] == "Alice Example"
        )
        self.assertEqual(
            export_alice["previous_best"]["100 FR"]["time_text"], "50.75"
        )

        pb_detail = fetch_swimmer_detail(connection, 1, pb_only=True)
        self.assertTrue(
            any(
                row["time_seconds"] == 50.75 and row["is_manual_pb"]
                for row in pb_detail["results"]
            )
        )
        all_detail = fetch_swimmer_detail(connection, 1)
        self.assertFalse(any(row["is_manual_pb"] for row in all_detail["results"]))

        connection.execute(
            """
            INSERT INTO swimmer_meets (
                swimmer_id, meet_id, meet_name, meet_date, meet_url, source_url
            ) VALUES (1, 77, 'Replacement Meet', '2025-10-01', '', 'replacement')
            """
        )
        connection.execute(
            """
            INSERT INTO results (
                swimmer_id, meet_id, season_id, swimmer_age, event_age,
                event_id, event_name, event_course, event_distance,
                event_stroke, num_legs, round_name, time_text, time_seconds,
                place_text, improvement_text, flags, result_url, source_url
            ) VALUES (
                1, 77, 29, 15, '15-16', '1|100|Y|dq',
                '100 Y Free', 'Y', 100, '1', 1, 'FIN', '1.00', 1.0,
                '', NULL, 'DQ', 'dq-result', 'replacement'
            )
            """
        )
        connection.commit()

        dq_sheet = build_spreadsheet_payload(
            connection,
            season_id="30",
            gender="F",
            age_group="15-16",
            course="Y",
        )
        self.assertEqual(
            dq_sheet["athletes"][0]["previous_best"]["100 FR"]["time_text"],
            "50.75",
        )

        connection.execute(
            """
            INSERT INTO results (
                swimmer_id, meet_id, season_id, swimmer_age, event_age,
                event_id, event_name, event_course, event_distance,
                event_stroke, num_legs, round_name, time_text, time_seconds,
                place_text, improvement_text, flags, result_url, source_url
            ) VALUES (
                1, 77, 29, 15, '15-16', '1|100|Y|replacement',
                '100 Y Free', 'Y', 100, '1', 1, 'FIN', '50.75', 50.75,
                '', NULL, NULL, 'replacement-result', 'replacement'
            )
            """
        )
        connection.commit()

        replaced_sheet = build_spreadsheet_payload(
            connection,
            season_id="30",
            gender="F",
            age_group="15-16",
            course="Y",
        )
        replacement = replaced_sheet["athletes"][0]["previous_best"]["100 FR"]
        self.assertEqual(replacement["meet_name"], "Replacement Meet")
        self.assertFalse(replacement["is_manual_pb"])
        replaced_detail = fetch_swimmer_detail(connection, 1, pb_only=True)
        self.assertFalse(any(row["is_manual_pb"] for row in replaced_detail["results"]))
        connection.close()

    def test_course_season_options_do_not_publish_future_long_course(self) -> None:
        from datetime import date

        from swimresults.results.groups.options import season_options

        self._configure_roster(
            season_id=30, course_type="long", swimmer_ids=(1,)
        )
        connection = connect_test_db(self.db_path)
        connection.row_factory = sqlite3.Row
        september_options = season_options(
            connection, reference_date=date(2026, 9, 25)
        )
        march_options = season_options(
            connection, reference_date=date(2027, 3, 1)
        )
        connection.close()

        self.assertIn("30:Y", {row["id"] for row in september_options})
        self.assertNotIn("30:L", {row["id"] for row in september_options})
        self.assertIn("30:L", {row["id"] for row in march_options})

    def test_group_times_export_uses_roster_and_entries_without_current_results(self) -> None:
        self._configure_roster(season_id=30, course_type="short", swimmer_ids=(1,))
        connection = connect_test_db(self.db_path)
        connection.row_factory = sqlite3.Row
        connection.execute(
            """
            INSERT INTO planned_meets (
                name, start_date, course, status, season_id,
                created_at, created_by, updated_at
            ) VALUES (
                'Entry Only Invite', '2026-09-12', 'Y', 'open', 30,
                '2026-09-01', 'test', '2026-09-01'
            )
            """
        )
        planned_meet_id = int(
            connection.execute(
                "SELECT planned_meet_id FROM planned_meets WHERE name = 'Entry Only Invite'"
            ).fetchone()[0]
        )
        connection.execute(
            """
            INSERT INTO planned_meet_entries (
                planned_meet_id, swimmer_id, event_key, entry_status,
                updated_at, updated_by
            ) VALUES (?, 1, '100 FR', 'entered', '2026-09-01', 'test')
            """,
            (planned_meet_id,),
        )
        connection.commit()

        sheets = build_export_sheets(connection, season_id=30, course_code="Y")
        connection.close()

        girls_15 = next(sheet for sheet in sheets if sheet["title"] == "Girls 15")
        alice = next(athlete for athlete in girls_15["athletes"] if athlete["name"] == "Alice Example")
        entry_meet = next(meet for meet in alice["meets"] if meet.get("planned_meet_id") == planned_meet_id)
        self.assertEqual(entry_meet["cells"]["100 FR"]["time_text"], "X")

        app = create_app(self.db_path)
        client = app.test_client()
        self._coach_login(client)
        csrf_token = self._csrf_token(client, "/club/fmc/team-results/group-sheet")
        response = client.post(
            "/club/fmc/spreadsheet/export/results/xlsx",
            data={
                "csrf_token": csrf_token,
                "season_id": "30",
                "gender": "F",
                "age_group": "15-16",
                "course": "Y",
                "export_group": "F|15-16",
            },
        )
        self.assertEqual(response.status_code, 200)
        workbook = load_workbook(io.BytesIO(response.data))
        self.assertIn("Girls 15", workbook.sheetnames)
        entry_row = next(
            row
            for row in workbook["Girls 15"].iter_rows()
            if row[1].value == "Entry Only Invite"
        )
        header_row = next(
            row
            for row in workbook["Girls 15"].iter_rows()
            if row[0].value == "Athlete"
        )
        event_columns = {cell.value: cell.column for cell in header_row}
        self.assertEqual(entry_row[event_columns["100 FR"] - 1].value, "X")

    def test_spreadsheet_results_query_filters_course_in_sql(self) -> None:
        connection = connect_test_db(self.db_path)
        connection.row_factory = sqlite3.Row
        statements: list[str] = []
        connection.set_trace_callback(statements.append)
        build_spreadsheet_payload(connection, season_id="29", gender="F", age_group="15-16", course="Y")
        connection.close()
        result_queries = [statement for statement in statements if "FROM results r" in statement]
        self.assertTrue(result_queries)
        self.assertTrue(all("r.event_course IN ('Y')" in statement for statement in result_queries))

    def test_build_spreadsheet_payload_filters_by_course(self) -> None:
        connection = connect_test_db(self.db_path)
        connection.row_factory = sqlite3.Row
        upsert_swimmers(
            connection,
            [
                Swimmer(
                    swimmer_id=6,
                    name="Maya Meters",
                    gender="F",
                    hometown="Lake Forest, IL",
                    roster_page=1,
                    roster_url="https://example.com/roster",
                    swimmer_url="https://example.com/swimmer/6",
                ),
            ],
            synced_at="2026-03-28T12:00:00+00:00",
        )
        replace_swimmer_results(
            connection,
            swimmer_id=6,
            swimmer_age=15,
            meets=[
                MeetReference(
                    swimmer_id=6,
                    meet_id=60,
                    meet_name="SCM Invite",
                    meet_date="2026-01-12",
                    meet_url="https://example.com/results/60",
                    source_url="https://example.com/api",
                )
            ],
            results=[
                SwimResult(
                    swimmer_id=6,
                    meet_id=60,
                    meet_name="Long Course Invite",
                    meet_date="2026-01-12",
                    season_id=29,
                    swimmer_age=15,
                    event_age="15-16",
                    event_id="1|100|M|1",
                    event_name="100 M Free",
                    event_course="M",
                    event_distance=100,
                    event_stroke="1",
                    num_legs=1,
                    round_name="PRE",
                    time_text="1:04.50",
                    time_seconds=64.50,
                    place_text="2",
                    improvement_text=None,
                    flags="PB",
                    result_url="https://example.com/results/60/time/1",
                    source_url="https://example.com/api",
                ),
            ],
            synced_at="2026-03-28T12:00:00+00:00",
        )
        self._add_roster_members(connection, (6,))

        short_course = build_spreadsheet_payload(connection, season_id="29", gender="F", age_group="15-16", course="Y")
        meter_course = build_spreadsheet_payload(connection, season_id="29", gender="F", age_group="15-16", course="M")

        self.assertEqual(short_course["filters"]["course"], "SCY")
        self.assertEqual(short_course["filters"]["course_code"], "Y")
        short_maya = next(athlete for athlete in short_course["athletes"] if athlete["name"] == "Maya Meters")
        self.assertEqual([meet["meet_id"] for meet in short_maya["meets"]], [10])
        self.assertFalse(short_maya["meets"][0]["participated"])
        self.assertEqual(short_maya["meets"][0]["cells"], {})
        self.assertEqual(meter_course["filters"]["course"], "SCM")
        self.assertEqual(meter_course["filters"]["course_code"], "S")
        self.assertIn("100 FR", meter_course["columns"])
        short_b = next(row for row in short_course["standard_rows"] if row["label"] == "B")
        meter_b = next(row for row in meter_course["standard_rows"] if row["label"] == "B")
        self.assertEqual(short_b["cells"]["50 FR"], "31.79")
        self.assertNotEqual(short_b["cells"]["50 FR"], meter_b["cells"]["50 FR"])
        meter_course_alias = build_spreadsheet_payload(
            connection,
            season_id="29",
            gender="F",
            age_group="15-16",
            course="SCM",
        )
        self.assertEqual(meter_course_alias["filters"]["course_code"], "S")
        self.assertEqual(meter_course_alias["standard_rows"], meter_course["standard_rows"])
        maya = next(athlete for athlete in meter_course["athletes"] if athlete["name"] == "Maya Meters")
        self.assertEqual(maya["meets"][0]["cells"]["100 FR"]["time_text"], "1:04.50")
        self.assertEqual(build_spreadsheet_payload(connection, season_id="29", gender="F", age_group="15-16", course="L")["filters"]["course"], "LCM")
        connection.close()

    def test_spreadsheet_uses_saved_senior_cuts_and_preserves_recorded_age(self) -> None:
        connection = connect_test_db(self.db_path)
        connection.row_factory = sqlite3.Row
        upsert_swimmers(
            connection,
            [
                Swimmer(
                    swimmer_id=5,
                    name="Erin Aged Up",
                    gender="F",
                    hometown="Evanston, IL",
                    roster_page=1,
                    roster_url="https://example.com/roster",
                    swimmer_url="https://example.com/swimmer/5",
                ),
            ],
            synced_at="2026-03-28T12:00:00+00:00",
        )
        replace_swimmer_results(
            connection,
            swimmer_id=5,
            swimmer_age=15,
            meets=[
                MeetReference(
                    swimmer_id=5,
                    meet_id=50,
                    meet_name="Winter Age Group Invite",
                    meet_date="2026-01-09",
                    meet_url="https://example.com/results/50",
                    source_url="https://example.com/api",
                )
            ],
            results=[
                SwimResult(
                    swimmer_id=5,
                    meet_id=50,
                    meet_name="Winter Age Group Invite",
                    meet_date="2026-01-09",
                    season_id=29,
                    swimmer_age=13,
                    event_age="0-109",
                    event_id="1|100|Y|1",
                    event_name="100 Y Free",
                    event_course="Y",
                    event_distance=100,
                    event_stroke="1",
                    num_legs=1,
                    round_name="PRE",
                    time_text="55.50",
                    time_seconds=55.50,
                    place_text="2",
                    improvement_text=None,
                    flags="PB",
                    result_url="https://example.com/results/50/time/1",
                    source_url="https://example.com/api",
                ),
            ],
            synced_at="2026-03-28T12:00:00+00:00",
        )
        self._add_roster_members(connection, (5,))

        payload = build_spreadsheet_payload(connection, season_id="29", gender="F", age_group="15-16")
        connection.close()

        aged_up = next(athlete for athlete in payload["athletes"] if athlete["name"] == "Erin Aged Up")
        self.assertEqual(aged_up["swimmer_age"], 15)
        self.assertEqual(aged_up["illinois_ages"], [13])
        best = aged_up["meets"][0]["cells"]["100 FR"]
        self.assertEqual(best["illinois_age_label"], "15-18")
        self.assertEqual(best["age_group"], "15-16")
        self.assertEqual(best["standards_basis"], {"kind": "current_comparison"})
        self.assertEqual(best["time_text"], "55.50")
        self.assertEqual(
            [(cut["meet_level"], cut["time"], cut["qualified"]) for cut in best["senior_cuts"]],
            [("winter_senior_regional", "59.09", True), ("winter_senior_champs", "53.39", False)],
        )
        self.assertIsNone(best["regional_cut"])
        self.assertIsNone(best["age_group_cut"])
        self.assertFalse(best["regional_qualified"])
        self.assertFalse(best["age_group_qualified"])
        qualified = [cut["label"] for cut in best["senior_cuts"] if cut["qualified"]]
        self.assertEqual(qualified, ["Regionals"])
        self.assertEqual({cut["season"] for cut in best["senior_cuts"]}, {"Winter"})
        self.assertNotIn("Regionals 13", [row["label"] for row in payload["top_cut_rows"]])
        self.assertNotIn("Age Groups 13", [row["label"] for row in payload["top_cut_rows"]])

    def test_build_spreadsheet_payload_uses_current_age_group_and_full_season_meets(self) -> None:
        connection = connect_test_db(self.db_path)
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
                    meet_date="2026-03-20",
                    meet_url="https://example.com/results/20",
                    source_url="https://example.com/api",
                )
            ],
            results=[
                SwimResult(
                    swimmer_id=3,
                    meet_id=20,
                    meet_name="April Invite",
                    meet_date="2026-03-20",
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
        self._add_roster_members(connection, (3, 4))
        payload = build_spreadsheet_payload(connection, season_id="29", gender="F", age_group="15-16")
        male_payload = build_spreadsheet_payload(connection, season_id="29", gender="M", age_group="11-12")
        connection.close()
        self.assertEqual([athlete["name"] for athlete in payload["athletes"]], ["Alice Example", "Cara Other"])
        alice = payload["athletes"][0]
        self.assertEqual([meet["meet_id"] for meet in alice["meets"]], [10, 20])
        self.assertTrue(alice["meets"][0]["participated"])
        self.assertFalse(alice["meets"][1]["participated"])
        self.assertEqual(male_payload["athletes"], [])

    def test_build_spreadsheet_payload_keeps_all_season_meets(self) -> None:
        connection = connect_test_db(self.db_path)
        connection.row_factory = sqlite3.Row
        upsert_swimmers(
            connection,
            [
                Swimmer(
                    swimmer_id=3,
                    name="Cara Team",
                    gender="F",
                    hometown="Oak Brook, IL",
                    roster_page=1,
                    roster_url="https://example.com/roster",
                    swimmer_url="https://example.com/swimmer/3",
                ),
                Swimmer(
                    swimmer_id=4,
                    name="Dana Team",
                    gender="F",
                    hometown="Elmhurst, IL",
                    roster_page=1,
                    roster_url="https://example.com/roster",
                    swimmer_url="https://example.com/swimmer/4",
                ),
            ],
            synced_at="2026-03-28T12:00:00+00:00",
        )
        common_meet = MeetReference(
            swimmer_id=3,
            meet_id=20,
            meet_name="Spring Team Invite",
            meet_date="2026-03-02",
            meet_url="https://example.com/results/20",
            source_url="https://example.com/api",
        )
        replace_swimmer_results(
            connection,
            swimmer_id=3,
            swimmer_age=15,
            meets=[common_meet],
            results=[
                SwimResult(
                    swimmer_id=3,
                    meet_id=20,
                    meet_name="Spring Team Invite",
                    meet_date="2026-03-02",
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
            swimmer_age=15,
            meets=[
                MeetReference(
                    swimmer_id=4,
                    meet_id=20,
                    meet_name="Spring Team Invite",
                    meet_date="2026-03-02",
                    meet_url="https://example.com/results/20",
                    source_url="https://example.com/api",
                )
            ],
            results=[
                SwimResult(
                    swimmer_id=4,
                    meet_id=20,
                    meet_name="Spring Team Invite",
                    meet_date="2026-03-02",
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
                    time_text="55.10",
                    time_seconds=55.10,
                    place_text="4",
                    improvement_text=None,
                    flags=None,
                    result_url="https://example.com/results/20/time/1",
                    source_url="https://example.com/api",
                ),
            ],
            synced_at="2026-03-28T12:00:00+00:00",
        )
        self._add_roster_members(connection, (3, 4))

        payload = build_spreadsheet_payload(connection, season_id="29", gender="F", age_group="15-16")
        connection.close()

        self.assertEqual([athlete["name"] for athlete in payload["athletes"]], ["Alice Example", "Cara Team", "Dana Team"])
        self.assertEqual({meet["meet_id"] for athlete in payload["athletes"] for meet in athlete["meets"]}, {10, 20})

    def test_spreadsheet_and_workbook_keep_a_meet_when_a_selected_group_swimmer_participated(self) -> None:
        connection = connect_test_db(self.db_path)
        connection.row_factory = sqlite3.Row
        connection.execute(
            """
            INSERT INTO swimmer_meets (
                swimmer_id, meet_id, meet_name, meet_date, meet_url, source_url
            ) VALUES (1, 41, 'Younger Age Meet', '2026-02-15', '', 'younger-age-meet')
            """
        )
        connection.execute(
            """
            INSERT INTO results (
                swimmer_id, meet_id, season_id, swimmer_age, event_age, event_id,
                event_name, event_course, event_distance, event_stroke, num_legs,
                round_name, time_text, time_seconds, place_text, improvement_text,
                flags, result_url, source_url
            ) VALUES (
                1, 41, 29, 15, '11-12', '1|50|Y|1',
                '50 Y Free', 'Y', 50, '1', 1,
                'FIN', '24.90', 24.9, '1', NULL,
                NULL, '', 'younger-age-meet'
            )
            """
        )
        connection.commit()

        payload = build_spreadsheet_payload(
            connection,
            season_id="29",
            gender="F",
            age_group="15-16",
            course="Y",
        )
        workbook_sheets = build_export_sheets(connection, season_id=29, course_code="Y")
        connection.close()

        payload_meets = {
            meet["meet_id"]
            for athlete in payload["athletes"]
            for meet in athlete["meets"]
        }
        girls_15 = next(sheet for sheet in workbook_sheets if sheet["title"] == "Girls 15")
        export_meets = {
            meet["meet_id"]
            for athlete in girls_15["athletes"]
            for meet in athlete["meets"]
        }
        self.assertIn(10, payload_meets)
        self.assertIn(41, payload_meets)
        self.assertIn(10, export_meets)
        self.assertIn(41, export_meets)

    def test_spreadsheet_meets_follow_group_participation_not_event_age_labels(self) -> None:
        connection = connect_test_db(self.db_path)
        connection.row_factory = sqlite3.Row
        upsert_swimmers(
            connection,
            [
                Swimmer(3, "Eleven Participant", "M", None, 1, "test://roster", "test://swimmer/3"),
                Swimmer(4, "Twelve Teammate", "M", None, 1, "test://roster", "test://swimmer/4"),
                Swimmer(5, "Senior Participant", "M", None, 1, "test://roster", "test://swimmer/5"),
                Swimmer(6, "Senior Teammate", "M", None, 1, "test://roster", "test://swimmer/6"),
            ],
            synced_at="2026-08-16T12:00:00+00:00",
        )
        connection.execute("UPDATE swimmers SET swimmer_age = 12 WHERE swimmer_id IN (3, 4)")
        connection.execute("UPDATE swimmers SET swimmer_age = 16 WHERE swimmer_id IN (5, 6)")
        replace_swimmer_results(
            connection,
            swimmer_id=3,
            swimmer_age=12,
            meets=[MeetReference(3, 51, "Age Group Meet", "2026-01-10", "", "age-group-meet")],
            results=[
                SwimResult(
                    3, 51, "Age Group Meet", "2026-01-10", 29, 12, "15-18",
                    "1|25|Y|1|age-group", "25 Y Free", "Y", 25, "1", 1,
                    "FIN", "58.10", 58.1, "1", None, None, "", "age-group-meet",
                )
            ],
            synced_at="2026-08-16T12:00:00+00:00",
        )
        replace_swimmer_results(
            connection,
            swimmer_id=5,
            swimmer_age=16,
            meets=[MeetReference(5, 52, "Senior Meet", "2026-01-20", "", "senior-meet")],
            results=[
                SwimResult(
                    5, 52, "Senior Meet", "2026-01-20", 29, 16, "11-12",
                    "1|100|Y|1|senior", "100 Y Free", "Y", 100, "1", 1,
                    "FIN", "52.10", 52.1, "1", None, None, "", "senior-meet",
                )
            ],
            synced_at="2026-08-16T12:00:00+00:00",
        )
        connection.commit()
        connection.close()
        self._configure_roster(season_id=29, course_type="short", swimmer_ids=(3, 4, 5, 6))

        app = create_app(self.db_path)
        client = app.test_client()
        self._coach_login(client)
        age_group_response = client.get(
            "/club/fmc/api/v1/reports/group-times?season_id=29&gender=M&age_group=11-12&course=Y"
        )
        senior_response = client.get(
            "/club/fmc/api/v1/reports/group-times?season_id=29&gender=M&age_group=15-16&course=Y"
        )
        self.assertEqual(age_group_response.status_code, 200)
        self.assertEqual(senior_response.status_code, 200)
        age_group_payload = response_data(age_group_response)
        senior_payload = response_data(senior_response)

        self.assertEqual(
            [athlete["name"] for athlete in age_group_payload["athletes"]],
            ["Eleven Participant", "Twelve Teammate"],
        )
        self.assertEqual(
            [athlete["name"] for athlete in senior_payload["athletes"]],
            ["Senior Participant", "Senior Teammate"],
        )
        self.assertEqual(
            [[meet["meet_id"] for meet in athlete["meets"]] for athlete in age_group_payload["athletes"]],
            [[51], [51]],
        )
        self.assertEqual(
            [[meet["meet_id"] for meet in athlete["meets"]] for athlete in senior_payload["athletes"]],
            [[52], [52]],
        )
        self.assertEqual(
            [[meet["participated"] for meet in athlete["meets"]] for athlete in age_group_payload["athletes"]],
            [[True], [False]],
        )
        self.assertEqual(
            [[meet["cells"] for meet in athlete["meets"]] for athlete in age_group_payload["athletes"]],
            [[{}], [{}]],
        )
        self.assertEqual(
            [[meet["participated"] for meet in athlete["meets"]] for athlete in senior_payload["athletes"]],
            [[True], [False]],
        )

    def test_aged_up_swimmer_brings_past_meet_into_current_group_only(self) -> None:
        connection = connect_test_db(self.db_path)
        connection.row_factory = sqlite3.Row
        upsert_swimmers(
            connection,
            [
                Swimmer(7, "Avery Aged Up", "M", None, 1, "test://roster", "test://swimmer/7"),
                Swimmer(8, "Taylor Teammate", "M", None, 1, "test://roster", "test://swimmer/8"),
            ],
            synced_at="2026-08-16T12:00:00+00:00",
        )
        connection.execute("UPDATE swimmers SET swimmer_age = 14 WHERE swimmer_id = 8")
        replace_swimmer_results(
            connection,
            swimmer_id=7,
            swimmer_age=13,
            meets=[MeetReference(7, 53, "Before Age Up", "2026-02-01", "", "before-age-up")],
            results=[
                SwimResult(
                    7, 53, "Before Age Up", "2026-02-01", 29, 12, "11-12",
                    "1|100|Y|1|before-age-up", "100 Y Free", "Y", 100, "1", 1,
                    "FIN", "59.10", 59.1, "1", None, None, "", "before-age-up",
                )
            ],
            synced_at="2026-08-16T12:00:00+00:00",
        )
        connection.commit()
        connection.close()
        self._configure_roster(season_id=29, course_type="short", swimmer_ids=(7, 8))

        app = create_app(self.db_path)
        client = app.test_client()
        self._coach_login(client)
        current_group_response = client.get(
            "/club/fmc/api/v1/reports/group-times?season_id=29&gender=M&age_group=13-14&course=Y"
        )
        former_group_response = client.get(
            "/club/fmc/api/v1/reports/group-times?season_id=29&gender=M&age_group=11-12&course=Y"
        )
        self.assertEqual(current_group_response.status_code, 200)
        self.assertEqual(former_group_response.status_code, 200)
        current_group = response_data(current_group_response)
        former_group = response_data(former_group_response)

        self.assertEqual([athlete["name"] for athlete in current_group["athletes"]], ["Taylor Teammate", "Avery Aged Up"])
        self.assertEqual(
            [[meet["meet_id"] for meet in athlete["meets"]] for athlete in current_group["athletes"]],
            [[53], [53]],
        )
        self.assertEqual(
            [[meet["participated"] for meet in athlete["meets"]] for athlete in current_group["athletes"]],
            [[False], [True]],
        )
        self.assertEqual(former_group["athletes"], [])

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
        self.assertEqual(classification["age_group_cut"], "0:56.99")
        self.assertTrue(classification["regional_qualified"])
        self.assertTrue(classification["age_group_qualified"])

    def test_classify_standard_keeps_national_standard_for_championship_meet(self) -> None:
        result = {
            "meet_name": "Illinois Swimming Speedo Age Group Championships",
            "swimmer_age": 13,
            "event_distance": 100,
            "event_stroke": "1",
            "event_course": "Y",
            "time_seconds": 55.50,
        }
        classification = classify_standard(result, "F")
        self.assertEqual(classification["standard_label"], "AAA")
        self.assertEqual(classification["standard_class"], "standard-aaa")
        self.assertEqual(classification["standard_profile"], "usa_motivational")

    def test_classify_standard_falls_back_to_national_when_metadata_has_no_match(self) -> None:
        result = {
            "meet_name": "Spring Invite",
            "swimmer_age": 15,
            "event_distance": 100,
            "event_stroke": "1",
            "event_course": "Y",
            "time_seconds": 52.10,
        }
        classification = classify_standard(result, "F")
        self.assertEqual(classification["standard_label"], "AAA")
        self.assertEqual(classification["standard_class"], "standard-aaa")
        self.assertEqual(classification["standard_profile"], "usa_motivational")

    def test_spreadsheet_cut_rows(self) -> None:
        rows = spreadsheet_cut_rows(13, "F", ["100 FR", "100 BK"])
        self.assertEqual([row["label"] for row in rows], ["Regionals", "Age Groups"])
        self.assertEqual(rows[0]["style"], "cutoff-regional")
        self.assertEqual(rows[0]["cells"]["100 FR"], "1:01.19")
        self.assertEqual(rows[1]["style"], "cutoff-age-group")
        self.assertEqual(rows[1]["cells"]["100 BK"], "1:02.99")
        scm_senior_rows = spreadsheet_cut_rows(16, "F", ["100 FR"], course="SCM")
        self.assertEqual(
            [row["label"] for row in scm_senior_rows],
            ["Winter Regionals", "Winter Championships", "Summer Regionals", "Summer Championships"],
        )

    def test_spreadsheet_cell_payload_includes_qualifier_flags(self) -> None:
        payload = spreadsheet_cell_payload(
            {
                "group_age": 13,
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
        self.assertEqual(payload["standards_basis"], {"kind": "current_comparison"})

    def test_api_routes(self) -> None:
        app = create_app(self.db_path)
        client = app.test_client()
        health_response = client.get("/health")
        self.assertEqual(health_response.status_code, 200)
        health_payload = health_response.get_json()
        self.assertEqual(health_payload, {"status": "ok"})
        results_connector = app.config["CONNECT_RESULTS_DB"]
        app.config["CONNECT_RESULTS_DB"] = lambda *args, **kwargs: self.fail("health used results connector")
        self.assertEqual(client.get("/health").status_code, 200)
        app.config["CONNECT_RESULTS_DB"] = results_connector
        robots_response = client.get("/robots.txt", follow_redirects=False)
        self.assertEqual(robots_response.status_code, 200)
        policy = RobotFileParser()
        policy.parse(robots_response.get_data(as_text=True).splitlines())
        for agent in ("Googlebot", "OAI-SearchBot", "archive.org_bot", "ArchiveBot"):
            self.assertTrue(policy.can_fetch(agent, "/"), agent)
        for agent in ("GPTBot", "Google-Extended", "CCBot", "UnlistedCrawler"):
            self.assertFalse(policy.can_fetch(agent, "/"), agent)
        self._coach_login(client)
        spreadsheet_page = client.get("/club/fmc/spreadsheet")
        self.assertEqual(spreadsheet_page.status_code, 200)
        spreadsheet_soup = BeautifulSoup(spreadsheet_page.data, "html.parser")
        self.assertIsNone(spreadsheet_soup.select_one('.sheet-filters select[x-model="courseFilter"]'))
        self.assertIsNotNone(spreadsheet_soup.select_one(".group-export-dialog"))
        self.assertIn("Choose a season and every age-group and gender combination", spreadsheet_page.get_data(as_text=True))
        swimmers_response = client.get("/club/fmc/api/v1/athletes?search=Alice&gender=F&age_group=15-16")
        self.assertEqual(swimmers_response.status_code, 200)
        self.assertEqual(len(response_data(swimmers_response)["swimmers"]), 1)
        standards_response = client.get("/club/fmc/api/v1/standards")
        self.assertEqual(standards_response.status_code, 200)
        self.assertGreater(len(response_data(standards_response)["standards"]), 0)
        options_response = client.get("/club/fmc/api/v1/reports/group-times/options")
        self.assertEqual(options_response.status_code, 200)
        option_seasons = response_data(options_response)["seasons"]
        self.assertIn(
            "2025-2026 Short Course",
            [row["label"] for row in option_seasons],
        )
        season_29 = [row["id"] for row in option_seasons if row["season_id"] == 29]
        self.assertLess(season_29.index("29:L"), season_29.index("29:Y"))
        self.assertIn("private", options_response.headers.get("Cache-Control", ""))
        self.assertNotIn("public", options_response.headers.get("Cache-Control", ""))
        spreadsheet_response = client.get("/club/fmc/api/v1/reports/group-times?season_id=29&gender=F&age_group=15-16")
        self.assertEqual(spreadsheet_response.status_code, 200)
        self.assertEqual(len(response_data(spreadsheet_response)["athletes"]), 1)

    def test_coach_age_group_controls_always_show_the_canonical_list(self) -> None:
        self._configure_roster(swimmer_ids=(1,))
        app = create_app(self.db_path)
        client = app.test_client()
        self._coach_login(client)

        roster_soup = BeautifulSoup(client.get("/club/fmc/roster").data, "html.parser")
        roster_payload = json.loads(roster_soup.select_one("#roster-page-data").string)
        self.assertEqual(roster_payload["age_groups"], list(AGE_GROUPS))

        results_soup = BeautifulSoup(client.get("/club/fmc/team-results/swimmers").data, "html.parser")
        self.assertEqual(
            [node.get("value") for node in results_soup.select(".results-age-filter input")],
            list(AGE_GROUPS),
        )
        self.assertEqual(response_data(client.get("/club/fmc/api/v1/reports/group-times/options"))["age_groups"], list(AGE_GROUPS))
        relay_page = client.get("/club/fmc/relays")
        self.assertEqual(relay_page.status_code, 200)
        relay_response = client.get("/club/fmc/api/v1/reports/relays?course=Y&gender=F&age_group=15-16&relay_type=400_free")
        self.assertEqual(relay_response.status_code, 200)
        self.assertIn("optimal", response_data(relay_response))
        detail_response = client.get("/club/fmc/api/v1/athletes/1")
        self.assertEqual(detail_response.status_code, 200)
        self.assertEqual(response_data(detail_response)["swimmer"]["name"], "Alice Example")
        self.assertEqual(response_data(detail_response)["results"][0]["standard_class"], "standard-aaa")
        pb_response = client.get("/club/fmc/api/v1/athletes/1?pb_only=1")
        self.assertEqual(pb_response.status_code, 200)
        self.assertEqual(len(response_data(pb_response)["results"]), 2)
        missing_response = client.get("/club/fmc/api/v1/athletes/2")
        self.assertEqual(missing_response.status_code, 404)

    def test_coach_dashboard_is_the_club_landing_page(self) -> None:
        app = create_app(self.db_path)
        client = app.test_client()
        self._coach_login(client)

        dashboard_response = client.get("/club/fmc/")
        self.assertEqual(dashboard_response.status_code, 200)
        soup = BeautifulSoup(dashboard_response.data, "html.parser")
        self.assertIsNotNone(soup.select_one(".dashboard-page"))
        self.assertEqual(soup.select_one(".dashboard-hero h1").get_text(strip=True), "Home")
        self.assertIn(b"Set up 2026-2027 Short Course", dashboard_response.data)
        self.assertIsNotNone(soup.select_one(".dashboard-season-setup"))
        self.assertNotIn(b"Edit current season", dashboard_response.data)
        self.assertIsNone(soup.select_one(".dashboard-stat-grid"))
        self.assertEqual(soup.select_one(".topnav-link.active").get_text(strip=True), "Home")
        shortcut_titles = [heading.get_text(" ", strip=True) for heading in soup.select(".dashboard-shortcut strong")]
        self.assertEqual(
            shortcut_titles,
            ["Meets", "Team Results", "Family Access", "Quick Tour"],
        )
        self.assertIsNone(soup.select_one("[data-dashboard-suggestion]"))
        self.assertIsNone(soup.select_one(".dashboard-filters"))
        self.assertIsNone(soup.select_one(".dashboard-next-task"))
        primary_labels = [link.get_text(" ", strip=True) for link in soup.select(".topnav-links > a")]
        self.assertEqual(primary_labels, ["Home", "Meets", "Roster", "Team Results"])

        roster_response = client.get("/club/fmc/roster")
        roster_soup = BeautifulSoup(roster_response.data, "html.parser")
        roster_payload = json.loads(roster_soup.select_one("#roster-page-data").string)
        self.assertEqual(roster_payload["swimmers"], [])
        self.assertIsNone(roster_soup.select_one("#add-swimmer-dialog"))
        self.assertIn(b"Set up current season", roster_response.data)

        alias_response = client.get("/club/fmc/dashboard")
        self.assertEqual(alias_response.status_code, 200)
        self.assertIn(b"dashboard-page", alias_response.data)

        results_response = client.get("/club/fmc/team-results/swimmers")
        self.assertEqual(results_response.status_code, 200)
        self.assertIn(b"results-root", results_response.data)
        self.assertNotIn(b"dashboard-page", results_response.data)
        results_soup = BeautifulSoup(results_response.data, "html.parser")
        self.assertIsNotNone(results_soup.select_one('select[x-model="resultSeasonKey"]'))
        self.assertIsNone(results_soup.select_one('select[x-model="courseFilter"]'))
        self.assertIsNotNone(results_soup.select_one(".results-meet-filter button.results-meet-trigger"))
        self.assertIsNotNone(results_soup.select_one('.results-meet-menu[aria-label="Filter by meet"]'))
        self.assertEqual(len(results_soup.select("main")), 1)
        self.assertIsNotNone(results_soup.select_one("h1"))
        self.assertIsNotNone(results_soup.select_one('.sidebar[aria-label="Swimmer list and filters"]'))
        self.assertIsNotNone(results_soup.select_one(".results-mobile-cards"))

        self.assertNotIn(b">Groups</a>", dashboard_response.data)

    def test_dashboard_and_roster_share_the_current_roster_and_upcoming_season(self) -> None:
        from datetime import UTC, datetime, timedelta

        from swimresults.shared.season import (
            course_type_for_date,
            dashboard_season_id_for_date,
            meet_season_id_for_date,
            roster_season_label,
        )

        today = datetime.now(UTC).date()
        dashboard_season_id = dashboard_season_id_for_date(today)
        upcoming_date = next(
            today + timedelta(days=offset)
            for offset in range(1, 40)
            if meet_season_id_for_date(today + timedelta(days=offset))
            == dashboard_season_id
        )
        self._configure_roster(swimmer_ids=(1,))
        app = create_app(self.db_path)
        client = app.test_client()
        self._coach_login(client)
        csrf_token = self._csrf_token(client, "/club/fmc/meets")
        save_meet_form(client,
            data={
                "csrf_token": csrf_token,
                "name": "September Opener",
                "start_date": upcoming_date.isoformat(),
                "course": "Y",
                "status": "draft",
            },
        )

        dashboard = BeautifulSoup(client.get("/club/fmc/").data, "html.parser")
        roster = BeautifulSoup(client.get("/club/fmc/roster").data, "html.parser")
        roster_payload = json.loads(roster.select_one("#roster-page-data").string)
        stat_values = {
            node.select_one(".dashboard-kicker").get_text(strip=True): node.select_one("strong").get_text(strip=True)
            for node in dashboard.select(".dashboard-stat")
        }
        self.assertEqual(stat_values["Active swimmers"], str(len(roster_payload["swimmers"])))
        self.assertEqual(stat_values["Upcoming"], "1")
        self.assertIn(
            roster_season_label(
                dashboard_season_id,
                course_type_for_date(today),
            ),
            dashboard.get_text(" ", strip=True),
        )

    def test_import_submit_route(self) -> None:
        from tests.test_submission_api import upload, headers, BASE
        from tests._submission_helpers import drain
        app = create_app(self.db_path)
        client = app.test_client()
        self._coach_login(client)
        contents = build_hy3_fixture(last_name="Example", first_name="Alice").encode('latin-1')
        response = upload(client, contents)
        self.assertEqual(response.status_code, 202)
        item = response.json['data']['submissions'][0]
        self.assertEqual(item['status'], 'uploaded')
        self.assertNotIn(self.tmpdir.name, response.get_data(as_text=True))
        drain(client)
        review = client.get(f'{BASE}/{item["id"]}/review')
        confirmed = client.post(f'{BASE}/{item["id"]}/confirm', json={}, headers=headers(client, **{'If-Match':review.headers['ETag']}))
        self.assertEqual(confirmed.status_code, 202)
        drain(client)
        self.assertEqual(client.get(f'{BASE}/{item["id"]}').json['data']['status'], 'completed')
        self.assertEqual(client.post('/club/fmc/api/imports', json={'paths':['anything.hy3']}).status_code, 404)
        self.assertEqual(client.get('/club/rise/api/v1/meet-results/submissions').status_code, 403)

    def test_hy3_test_routes(self) -> None:
        app = create_app(self.db_path)
        client = app.test_client()
        self._coach_login(client)
        hy3_path = Path(self.tmpdir.name) / "sample.hy3"
        hy3_path.write_text(build_hy3_fixture(last_name="Example", first_name="Alice"), encoding="latin-1")
        csrf_token = self._csrf_token(client, "/club/fmc/upload/")
        zip_payload = io.BytesIO()
        with ZipFile(zip_payload, "w") as archive:
            archive.writestr(hy3_path.name, hy3_path.read_bytes())

        upload_response = upload_review(client,
            data={"csrf_token": csrf_token, "hy3_files": [(io.BytesIO(zip_payload.getvalue()), "meet-files.zip")]},
            content_type="multipart/form-data",
            follow_redirects=True,
        )

        self.assertEqual(upload_response.status_code, 200)
        self.assertIn(b"Add only this meet", upload_response.data)
        self.assertIn(b"Do not add this meet", upload_response.data)
        self.assertNotIn(b"Past result files", upload_response.data)
        preview_soup = BeautifulSoup(upload_response.data, "html.parser")
        self.assertIsNone(preview_soup.select_one(".import-team-codes"))
        saved_filename = preview_soup.select_one('input[name="filenames"]')["value"]
        confirm_response = confirm_review(client,
            data={
                "csrf_token": csrf_token,
                "filenames": saved_filename,
                "mode_0": "club",
                "team_codes_0": "OUTSIDE",
            },
            follow_redirects=True,
        )
        self.assertEqual(confirm_response.status_code, 200)
        self.assertIn(b"The results were added", confirm_response.data)
        upload_page = client.get("/club/fmc/upload/")
        self.assertEqual(upload_page.status_code, 200)
        self.assertIn(b"Add meet results", upload_page.data)
        self.assertIn(b"Past result files", upload_page.data)
        self.assertIn(b"sample.hy3", upload_page.data)
        self.assertIn(b'class="content-page import-page"', upload_page.data)
        self.assertEqual(client.get("/club/fmc/test/").status_code, 404)

        second_upload = upload_review(client,
            data={
                "csrf_token": csrf_token,
                "hy3_files": (
                    io.BytesIO(
                        build_hy3_fixture(
                            last_name="Second",
                            first_name="Swimmer",
                            usaswimming_id="SECOND12345678",
                        ).encode("latin-1")
                    ),
                    "sample.hy3",
                ),
            },
            content_type="multipart/form-data",
            follow_redirects=False,
        )
        self.assertEqual(second_upload.status_code, 200)
        self.assertIn(b"Add only this meet", second_upload.data)
        saved_uploads = sorted((self.db_path.parent / "hy3_uploads" / "fmc").glob("*sample.hy3"))
        self.assertEqual(len(saved_uploads), 2)
        self.assertNotEqual(saved_uploads[0].read_bytes(), saved_uploads[1].read_bytes())

    def test_upload_limit_returns_a_friendly_error(self) -> None:
        app = create_app(self.db_path)
        client = app.test_client()
        self._coach_login(client)
        csrf_token = self._csrf_token(client, "/club/fmc/upload/")
        app.config["MAX_CONTENT_LENGTH"] = 256

        response = upload_review(client,
            data={
                "csrf_token": csrf_token,
                "hy3_files": (io.BytesIO(b"x" * 2048), "large.hy3"),
            },
            content_type="multipart/form-data",
        )

        self.assertEqual(response.status_code, 413)
        self.assertEqual(response.json["error"]["code"], "upload_too_large")
        self.assertIn(b"cannot be imported because", response.data)

        app = create_app(self.db_path)
        client = app.test_client()
        self._coach_login(client)
        csrf_token = self._csrf_token(client, "/club/fmc/upload/")
        too_many_response = upload_review(client,
            data={
                "csrf_token": csrf_token,
                "hy3_files": [
                    (io.BytesIO(b"1"), f"meet-{index:03d}.hy3")
                    for index in range(101)
                ],
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(too_many_response.status_code, 400)
        self.assertIn(b"contains 101 selected files; the limit is 100", too_many_response.data)

    def test_club_prefix_routes_and_urls(self) -> None:
        app = create_app(self.db_path)
        client = app.test_client()

        response = client.get("/club/fmc/login")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login?", response.headers["Location"])
        login = client.get(response.headers["Location"])
        html = login.data.decode("utf-8")
        self.assertIn('action="/login"', html)
        soup = BeautifulSoup(login.data, "html.parser")
        prefix_meta = soup.find("meta", attrs={"name": "swimresults-club-prefix"})
        self.assertIsNotNone(prefix_meta)
        self.assertEqual(prefix_meta.get("content"), "")

        unknown = client.get("/club/unknown/login")
        self.assertEqual(unknown.status_code, 404)

    def test_visible_coach_navigation_links_resolve_inside_the_club(self) -> None:
        app = create_app(self.db_path)
        client = app.test_client()
        self._coach_login(client)

        response = client.get("/club/fmc/team-results/swimmers")
        self.assertEqual(response.status_code, 200)
        soup = BeautifulSoup(response.data, "html.parser")
        links = {
            str(anchor.get("href"))
            for anchor in soup.select(".topnav-links a[href]")
            if anchor.get("href") and "logout" not in str(anchor.get("href"))
        }

        self.assertIn("/club/fmc/team-results/swimmers", links)
        self.assertIn("/club/fmc/share-links", links)
        self.assertIn("/club/fmc/help", links)
        self.assertIsNotNone(soup.select_one(".topnav-more summary"))
        self.assertIsNone(soup.select_one('.topnav-links > a[href="/club/fmc/share-links"]'))
        self.assertIsNotNone(soup.select_one('.topnav-more-menu a[href="/club/fmc/share-links"]'))
        self.assertIsNotNone(soup.select_one(".team-results-tabs-sidebar"))
        self.assertIsNone(soup.select_one('.team-results-tabs-sidebar a[href="/club/fmc/relays"]'))
        self.assertIsNotNone(soup.select_one('.topnav-more-menu a[href="/club/fmc/relays"]'))
        for href in links:
            with self.subTest(href=href):
                self.assertNotEqual(client.get(href, follow_redirects=False).status_code, 404)

    def test_compact_team_results_and_dynamic_workflow_markup(self) -> None:
        app = create_app(self.db_path)
        client = app.test_client()
        self._coach_login(client)

        spreadsheet_response = client.get("/club/fmc/team-results/group-sheet")
        self.assertEqual(spreadsheet_response.status_code, 200)
        spreadsheet_soup = BeautifulSoup(spreadsheet_response.data, "html.parser")
        self.assertIsNone(spreadsheet_soup.find("h1", string="Group Sheets"))
        self.assertIsNotNone(spreadsheet_soup.select_one(".sheet-view-bar .team-results-tabs"))
        script_sources = [str(script.get("src")).split("?")[0] for script in spreadsheet_soup.select("script[src]")]
        self.assertEqual(script_sources[:-1], [
            "/static/icons.js", "/static/lib.js", "/static/bootstrap.js", "/static/nav.js",
            "/static/dynamic_pages.js", "/static/team_results.js",
            "/static/sheet.js", "/static/share.js",
        ])
        self.assertEqual(script_sources[-1], "/static/vendor/alpine-3.14.8.min.js")
        self.assertTrue(all(script.has_attr("defer") for script in spreadsheet_soup.select("script[src]")))
        self.assertEqual(len(spreadsheet_soup.select('link[data-page-asset]')), 1)
        results_html = client.get("/club/fmc/team-results/swimmers").get_data(as_text=True)
        self.assertIn('x-data="analysisPanel"', results_html)
        self.assertNotIn('x-data="analysisPanel" x-init="init()"', results_html)

        meets_response = client.get("/club/fmc/meets")
        self.assertEqual(meets_response.status_code, 200)
        meets_soup = BeautifulSoup(meets_response.data, "html.parser")
        self.assertIsNotNone(meets_soup.select_one('[data-dynamic-page-root="meets"]'))
        self.assertIsNotNone(meets_soup.select_one('form[x-data="apiMeetForm"]'))

        import_response = client.get("/club/fmc/upload/")
        self.assertEqual(import_response.status_code, 200)
        import_soup = BeautifulSoup(import_response.data, "html.parser")
        self.assertIsNotNone(import_soup.select_one('[data-dynamic-page-root="imports"]'))
        self.assertIsNotNone(import_soup.select_one("form.import-upload-form"))

    def test_visible_club_page_links_do_not_return_not_found(self) -> None:
        email = "link-check@fmcaquatic.com"
        password = "LinkCheckPassword123!"
        insert_coach_account(
            self.db_path,
            email=email,
            password_hash=generate_password_hash(password),
            club_slug="fmc",
            role="admin",
        )
        app = create_app(self.db_path)
        client = app.test_client()
        self._coach_login_custom(client, club_slug="fmc", email=email, password=password)

        pages = (
            "/club/fmc/team-results/swimmers",
            "/club/fmc/team-results/group-sheet",
            "/club/fmc/meets",
            "/club/fmc/upload/",
            "/club/fmc/share-links",
            "/club/fmc/manage",
            "/club/fmc/relays",
            "/club/fmc/help",
        )
        checked: set[str] = set()
        for page_path in pages:
            response = client.get(page_path)
            self.assertEqual(response.status_code, 200, page_path)
            soup = BeautifulSoup(response.data, "html.parser")
            for anchor in soup.find_all("a", href=True):
                href = str(anchor.get("href") or "").split("#", 1)[0]
                if not href or not href.startswith("/") or "logout" in href or href in checked:
                    continue
                checked.add(href)
                with self.subTest(page=page_path, href=href):
                    self.assertNotEqual(client.get(href, follow_redirects=False).status_code, 404)

    def test_rise_example_login_uses_rise_context(self) -> None:
        app = create_app(self.db_path)
        client = app.test_client()

        csrf_token = self._csrf_token(client, "/login")
        login_response = client.post(
            "/login",
            data={"csrf_token": csrf_token, "email": "example@example.com", "password": "1234", "next": "/club/rise/"},
            follow_redirects=False,
        )

        self.assertEqual(login_response.status_code, 302)
        self.assertEqual(login_response.headers.get("Location"), "/club/rise/")

        home_response = client.get("/club/rise/")
        self.assertEqual(home_response.status_code, 200)
        html = home_response.data.decode("utf-8")
        self.assertIn("<title>Home · RISE</title>", html)
        self.assertIn("Rise Aquatic Club", html)
        self.assertIn('<span class="topnav-club">RISE</span>', html)
        self.assertNotIn('<span class="topnav-brand-word">FMC Swim</span>', html)

    def test_fmc_and_rise_club_routes_use_same_framework(self) -> None:
        app = create_app(self.db_path)

        for slug, title, club_name in (
            ("fmc", "Home · FMC", "FMC Swim"),
            ("rise", "Home · RISE", "Rise Aquatic Club"),
        ):
            with self.subTest(club=slug):
                client = app.test_client()
                csrf_token = self._csrf_token(client, "/login")
                login_response = client.post(
                    "/login",
                    data={"csrf_token": csrf_token, "email": "example@example.com", "password": "1234", "next": f"/club/{slug}/"},
                    follow_redirects=False,
                )
                self.assertEqual(login_response.status_code, 302)
                self.assertEqual(login_response.headers.get("Location"), f"/club/{slug}/")

                home_response = client.get(f"/club/{slug}/")
                self.assertEqual(home_response.status_code, 200)
                html = home_response.data.decode("utf-8")
                self.assertIn(f"<title>{title}</title>", html)
                self.assertIn(club_name, html)
                self.assertIn(f'<span class="topnav-club">{slug.upper()}</span>', html)
                soup = BeautifulSoup(home_response.data, "html.parser")
                prefix_meta = soup.find("meta", attrs={"name": "swimresults-club-prefix"})
                self.assertIsNotNone(prefix_meta)
                self.assertEqual(prefix_meta.get("content"), f"/club/{slug}")

                for path in (
                    f"/club/{slug}/spreadsheet",
                    f"/club/{slug}/relays",
                    f"/club/{slug}/share-links",
                    f"/club/{slug}/upload/",
                    f"/club/{slug}/api/v1/athletes",
                    f"/club/{slug}/api/v1/reports/group-times/options",
                    f"/club/{slug}/api/v1/standards",
                ):
                    response = client.get(path)
                    self.assertEqual(response.status_code, 200, path)

    def test_other_club_session_does_not_render_rise_login_as_authenticated(self) -> None:
        app = create_app(self.db_path)
        client = app.test_client()

        csrf_token = self._csrf_token(client, "/login")
        login_response = client.post(
            "/login",
            data={"csrf_token": csrf_token, "email": "example@example.com", "password": "1234", "next": "/club/fmc/"},
            follow_redirects=False,
        )
        self.assertEqual(login_response.status_code, 302)

        rise_login_response = client.get("/club/rise/login")
        self.assertEqual(rise_login_response.status_code, 302)
        self.assertIn("/login?", rise_login_response.headers["Location"])
        rise_root_response = client.get("/club/rise/")
        self.assertEqual(rise_root_response.status_code, 200)
        self.assertIn("From meet file to every swimmer’s times.".encode(), rise_root_response.data)
        self.assertNotIn(b"<table", rise_root_response.data)
        self.assertEqual(client.get("/club/fmc/api/v1/athletes").status_code, 200)

    def test_public_homepage_shows_auth_gateway_without_club_table(self) -> None:
        app = create_app(self.db_path)
        client = app.test_client()

        response = client.get("/")

        self.assertEqual(response.status_code, 200)
        self.assertIn("From meet file to every swimmer’s times.".encode(), response.data)
        self.assertEqual(response.data.count(b'href="/login"'), 1)
        self.assertEqual(response.data.count(b'href="/signup"'), 1)
        self.assertNotIn(b"<table", response.data)
        self.assertNotIn(b'href="/club/fmc/signup"', response.data)
        self.assertNotIn(b'href="/club/rise/signup"', response.data)
        self.assertNotIn(b"/club/fmc/login", response.data)
        self.assertNotIn(b"/club/rise/login", response.data)

    def test_public_homepage_redirects_authenticated_coach_to_club(self) -> None:
        app = create_app(self.db_path)
        client = app.test_client()

        self._coach_login(client)
        response = client.get("/", follow_redirects=False)

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers.get("Location"), "/club/fmc/")

    def test_bare_tenant_routes_are_not_registered(self) -> None:
        app = create_app(self.db_path)
        client = app.test_client()

        page_paths = [ "/results", "/spreadsheet", "/relays", "/share-links"]
        for path in page_paths:
            with self.subTest(path=path):
                response = client.get(path, follow_redirects=False)
                self.assertEqual(response.status_code, 404)
        self.assertEqual(client.get("/test/").status_code, 404)

        api_response = client.get("/api/v1/athletes")
        self.assertEqual(api_response.status_code, 404)
        self.assertEqual(api_response.json["error"]["code"], "not_found")

    def test_bare_api_requires_explicit_tenant_even_when_authenticated(self) -> None:
        app = create_app(self.db_path)
        client = app.test_client()

        csrf_token = self._csrf_token(client, "/login")
        login_response = client.post(
            "/login",
            data={"csrf_token": csrf_token, "email": "example@example.com", "password": "1234", "next": "/club/rise/"},
            follow_redirects=False,
        )
        self.assertEqual(login_response.status_code, 302)

        prefixed_response = client.get("/club/rise/api/v1/athletes")
        bare_response = client.get("/api/v1/athletes")

        self.assertEqual(prefixed_response.status_code, 200)
        self.assertEqual(bare_response.status_code, 404)
        self.assertEqual(bare_response.json["error"]["code"], "not_found")

        csrf_token = self._csrf_token(client, "/club/rise/share-links")
        create_link_response = client.post(
            "/api/v1/access/family-links",
            data={
                "csrf_token": csrf_token,
                "label": "Rise Spreadsheet",
                "expires_hours": "24",
                "share_scope": "spreadsheet_all",
            },
        )
        self.assertEqual(create_link_response.status_code, 404)
        self.assertEqual(create_link_response.json["error"]["code"], "not_found")

        prefixed_create_response = client.post(
            "/club/rise/api/v1/access/family-links",
            json={
                "label": "Rise Spreadsheet Prefixed",
                "expires_hours": "24",
                "share_scope": "spreadsheet_all",
            },
            headers={
                "X-CSRF-Token": csrf_token,
                "Idempotency-Key": "rise-family-link-test",
            },
        )
        self.assertEqual(prefixed_create_response.status_code, 200)
        prefixed_link_url = response_data(prefixed_create_response)["created_link_url"]
        self.assertIn("/club/rise/share/access/", prefixed_link_url)
        self.assertNotIn("/club/rise/club/rise/", prefixed_link_url)

    def test_coach_signup_enforces_email_domain(self) -> None:
        from unittest.mock import patch

        app = create_app(self.db_path)
        client = app.test_client()

        signup_page = client.get("/club/fmc/signup")
        self.assertEqual(signup_page.status_code, 200)
        csrf_token = self._csrf_token(client, "/club/fmc/signup")

        bad_domain_response = client.post(
            "/club/fmc/signup",
            data={
                "csrf_token": csrf_token,
                "email": "coach@riseaquaticclub.com",
                "password": "LongPassword123",
                "confirm_password": "LongPassword123",
            },
            follow_redirects=True,
        )
        self.assertEqual(bad_domain_response.status_code, 200)
        self.assertIn(b"Email domain does not match this club", bad_domain_response.data)

        csrf_token = self._csrf_token(client, "/club/fmc/signup")
        # Patch the verification email send so tests don't hit Resend.
        with patch("swimresults.access.email.send_email", return_value=True):
            good_signup_response = client.post(
                "/club/fmc/signup",
                data={
                    "csrf_token": csrf_token,
                    "email": "coach@fmcaquatic.com",
                    "password": "LongPassword123",
                    "confirm_password": "LongPassword123",
                },
                follow_redirects=False,
            )
        self.assertEqual(good_signup_response.status_code, 302)
        self.assertIn("/login", good_signup_response.location)

        # Self-service signup creates an unverified, inactive account that
        # cannot log in until the email is verified AND an admin approves
        # for full access.
        csrf_token = self._csrf_token(client, "/login")
        login_response = client.post(
            "/login",
            data={
                "csrf_token": csrf_token,
                "email": "coach@fmcaquatic.com",
                "password": "LongPassword123",
            },
            follow_redirects=False,
        )
        self.assertEqual(login_response.status_code, 200)
        # Right password but unverified → "Email not verified" hint.
        self.assertIn(b"Email not verified", login_response.data)

        # Simulate clicking the verification link by marking the account
        # verified directly. After verification, login should work with
        # a read-only session even though `is_active=0`.
        connection = connect_test_db(self.db_path)
        try:
            connection.execute(
                "UPDATE coach_accounts SET email_verified_at = ? "
                "WHERE email = ? AND club_slug = ?",
                ("2026-04-26T00:00:00+00:00", "coach@fmcaquatic.com", "fmc"),
            )
            connection.commit()
        finally:
            connection.close()

        csrf_token = self._csrf_token(client, "/login")
        verified_login = client.post(
            "/login",
            data={
                "csrf_token": csrf_token,
                "email": "coach@fmcaquatic.com",
                "password": "LongPassword123",
            },
            follow_redirects=False,
        )
        self.assertEqual(verified_login.status_code, 302)
        self.assertEqual(verified_login.headers.get("Location"), "/club/fmc/")
        client.get("/club/fmc/logout")

        # After admin approval (is_active=1), the same credentials still work.
        connection = connect_test_db(self.db_path)
        try:
            connection.execute(
                "UPDATE coach_accounts SET is_active = 1, approved_at = ? "
                "WHERE email = ? AND club_slug = ?",
                ("2026-04-26T00:00:00+00:00", "coach@fmcaquatic.com", "fmc"),
            )
            connection.commit()
        finally:
            connection.close()

        csrf_token = self._csrf_token(client, "/login")
        approved_login = client.post(
            "/login",
            data={
                "csrf_token": csrf_token,
                "email": "coach@fmcaquatic.com",
                "password": "LongPassword123",
            },
            follow_redirects=False,
        )
        self.assertEqual(approved_login.status_code, 302)
        self.assertEqual(approved_login.headers.get("Location"), "/club/fmc/")

    def test_signup_sends_verification_email_and_link_grants_readonly(self) -> None:
        from unittest.mock import patch

        captured: dict[str, str] = {}

        def fake_send(*, to: str, club_name: str, verify_url: str) -> bool:
            captured["to"] = to
            captured["club_name"] = club_name
            captured["verify_url"] = verify_url
            return True

        with patch("swimresults.access.accounts_web.send_verification_email", side_effect=fake_send):
            app = create_app(self.db_path)
            client = app.test_client()
            token = self._csrf_token(client, "/club/fmc/signup")
            resp = client.post(
                "/club/fmc/signup",
                data={
                    "csrf_token": token,
                    "email": "verifier@fmcaquatic.com",
                    "password": "LongPassword123",
                    "confirm_password": "LongPassword123",
                },
                follow_redirects=False,
            )
            self.assertEqual(resp.status_code, 302)
            self.assertIn("verify_url", captured)
            verify_url = captured["verify_url"]
            verify_path = "/" + verify_url.split("://", 1)[1].split("/", 1)[1]
            wrong_club_path = verify_path.replace("/club/fmc/", "/club/rise/", 1)
            wrong_club = client.get(wrong_club_path, follow_redirects=False)
            self.assertEqual(wrong_club.status_code, 403)
            verify_resp = client.get(verify_path, follow_redirects=False)
            self.assertEqual(verify_resp.status_code, 200)
            self.assertIn(b"You're all set", verify_resp.data)

            # Verified-but-unapproved coach can log in with view-only scope.
            csrf = self._csrf_token(client, "/login")
            login_resp = client.post(
                "/login",
                data={
                    "csrf_token": csrf,
                    "email": "verifier@fmcaquatic.com",
                    "password": "LongPassword123",
                },
                follow_redirects=False,
            )
            self.assertEqual(login_resp.status_code, 302)
            # View-only scope: results page is reachable...
            results_resp = client.get("/club/fmc/", follow_redirects=False)
            self.assertEqual(results_resp.status_code, 200)
            read_only_soup = BeautifulSoup(results_resp.data, "html.parser")
            read_only_hrefs = {
                str(anchor.get("href"))
                for anchor in read_only_soup.find_all("a", href=True)
            }
            self.assertIn("/club/fmc/team-results/swimmers", read_only_hrefs)
            self.assertNotIn("/club/fmc/upload/", read_only_hrefs)
            self.assertNotIn("/club/fmc/share-links", read_only_hrefs)
            self.assertNotIn("/club/fmc/meets", read_only_hrefs)
            # ...but share-link creation and HY3 upload are gated.
            share_resp = client.get("/club/fmc/share-links", follow_redirects=False)
            self.assertEqual(share_resp.status_code, 403)
            upload_resp = client.get("/club/fmc/upload/", follow_redirects=False)
            self.assertEqual(upload_resp.status_code, 403)

            # Reusing the verification token a second time fails.
            replay = client.get(verify_path, follow_redirects=False)
            self.assertEqual(replay.status_code, 403)

    def test_password_reset_email_is_single_use_and_changes_password(self) -> None:
        from unittest.mock import patch

        captured: dict[str, str] = {}

        def fake_send(*, to: str, club_name: str, reset_url: str) -> bool:
            captured.update(to=to, club_name=club_name, reset_url=reset_url)
            return True

        with patch("swimresults.access.accounts_web.send_password_reset_email", side_effect=fake_send):
            app = create_app(self.db_path)
            client = app.test_client()
            csrf_token = self._csrf_token(client, "/club/fmc/forgot-password")
            response = client.post(
                "/club/fmc/forgot-password",
                data={"csrf_token": csrf_token, "email": "example@example.com"},
            )
            self.assertEqual(response.status_code, 200)
            self.assertIn(b"If an eligible account matches", response.data)
            self.assertEqual(captured["to"], "example@example.com")

            reset_path = "/" + captured["reset_url"].split("://", 1)[1].split("/", 1)[1]
            reset_csrf = self._csrf_token(client, reset_path)
            reset_response = client.post(
                reset_path,
                data={
                    "csrf_token": reset_csrf,
                    "password": "UpdatedPassword123!",
                    "confirm_password": "UpdatedPassword123!",
                },
                follow_redirects=False,
            )
            self.assertEqual(reset_response.status_code, 302)
            self.assertIn("password_reset=1", reset_response.headers["Location"])
            self.assertEqual(client.get(reset_path).status_code, 403)

            old_csrf = self._csrf_token(client, "/login")
            old_login = client.post(
                "/login",
                data={"csrf_token": old_csrf, "email": "example@example.com", "password": "1234", "next": "/club/fmc/"},
            )
            self.assertEqual(old_login.status_code, 200)
            self.assertIn(b"Invalid coach credentials", old_login.data)
            self._coach_login_custom(
                client,
                club_slug="fmc",
                email="example@example.com",
                password="UpdatedPassword123!",
            )

    def test_password_reset_response_does_not_reveal_unknown_or_unverified_accounts(self) -> None:
        from unittest.mock import patch

        insert_coach_account(
            self.db_path,
            email="not-verified@fmcaquatic.com",
            password_hash=generate_password_hash("Unverified123!"),
            club_slug="fmc",
            is_active=0,
            approved_at=None,
        )
        with patch("swimresults.access.accounts_web.send_password_reset_email") as send_reset:
            app = create_app(self.db_path)
            for email in ("unknown@fmcaquatic.com", "not-verified@fmcaquatic.com"):
                client = app.test_client()
                csrf_token = self._csrf_token(client, "/club/fmc/forgot-password")
                response = client.post(
                    "/club/fmc/forgot-password",
                    data={"csrf_token": csrf_token, "email": email},
                )
                self.assertEqual(response.status_code, 200)
                self.assertIn(b"If an eligible account matches", response.data)
            send_reset.assert_not_called()

    def test_share_link_parent_access_is_read_only(self) -> None:
        app = create_app(self.db_path)
        client = app.test_client()

        unauth_response = client.get("/club/fmc/api/v1/athletes")
        self.assertEqual(unauth_response.status_code, 401)

        self._coach_login(client)
        page_response = client.get("/club/fmc/share-links")
        self.assertEqual(page_response.status_code, 200)
        page_soup = BeautifulSoup(page_response.data, "html.parser")
        create_form = page_soup.select_one('form.share-create-form[action="/club/fmc/share-links"]')
        self.assertIsNotNone(create_form)
        self.assertEqual(create_form.select_one('input[name="label"]').get("placeholder"), "Parents")
        self.assertIsNotNone(create_form.select_one('select[name="share_scope"]'))
        self.assertIsNotNone(create_form.select_one('select[name="expires_option"] option[value="never"][selected]'))
        csrf_token = self._csrf_token(client, "/club/fmc/share-links")
        create_link_response = client.post(
            "/club/fmc/share-links",
            data={"csrf_token": csrf_token, "label": "Parents"},
            follow_redirects=False,
        )
        self.assertEqual(create_link_response.status_code, 303)
        self.assertRegex(create_link_response.headers["Location"], r"/club/fmc/share-links\?created=\d+$")
        create_link_response = client.get(create_link_response.headers["Location"])
        self.assertEqual(create_link_response.status_code, 200)
        self.assertIn(b"Access link ready", create_link_response.data)
        html = create_link_response.data.decode("utf-8")
        match = re.search(r"/club/fmc/share/access/[A-Za-z0-9_-]+", html)
        self.assertIsNotNone(match)
        share_path = match.group(0)
        raw_share_token = share_path.rsplit("/", 1)[-1]

        preview_response = client.get(share_path, follow_redirects=False)
        self.assertEqual(preview_response.status_code, 302)
        with client.session_transaction() as coach_session:
            self.assertEqual(coach_session["auth_role"], "coach")

        connection = connect_test_db(self.db_path)
        try:
            self.assertIsNone(connection.execute(
                "SELECT expires_at FROM share_links ORDER BY share_link_id DESC LIMIT 1"
            ).fetchone()[0])
        finally:
            connection.close()
        self.assertIn(b">Never<", create_link_response.data)

        client.get("/club/fmc/logout")
        share_access_response = client.get(share_path, follow_redirects=False)
        self.assertEqual(share_access_response.status_code, 302)

        connection = connect_test_db(self.db_path)
        try:
            audit_path = connection.execute(
                "SELECT path FROM audit_logs WHERE action = 'share.accessed' ORDER BY audit_log_id DESC"
            ).fetchone()[0]
        finally:
            connection.close()
        self.assertEqual(audit_path, "/club/fmc/share/access/<token>")
        self.assertNotIn(raw_share_token, audit_path)

        parent_read_response = client.get("/club/fmc/api/v1/athletes")
        self.assertEqual(parent_read_response.status_code, 200)

        parent_results_page = client.get("/club/fmc/")
        self.assertEqual(parent_results_page.status_code, 200)
        self.assertIn(b"app-topnav", parent_results_page.data)
        self.assertIn(b">Results</a>", parent_results_page.data)
        self.assertIn(b">Quick Tour</a>", parent_results_page.data)
        self.assertNotIn(b">Spreadsheet</a>", parent_results_page.data)
        self.assertNotIn(b">Relays</a>", parent_results_page.data)
        self.assertNotIn(b">Upload</a>", parent_results_page.data)
        self.assertNotIn(b">Links</a>", parent_results_page.data)

        parent_spreadsheet_page = client.get("/club/fmc/spreadsheet")
        self.assertEqual(parent_spreadsheet_page.status_code, 403)

        parent_upload_page = client.get("/club/fmc/upload/")
        self.assertEqual(parent_upload_page.status_code, 403)

        parent_write_response = client.post("/club/fmc/api/v1/meet-results/submissions", json={})
        self.assertEqual(parent_write_response.status_code, 403)

    def test_share_link_url_is_retrievable_after_creation(self) -> None:
        # Coaches need to be able to look up an existing link's URL from the
        # share-links page (so they can re-share it without revoking and
        # re-creating). The plaintext token is persisted alongside its hash.
        app = create_app(self.db_path)
        client = app.test_client()

        self._coach_login(client)
        csrf_token = self._csrf_token(client, "/club/fmc/share-links")
        create_link_response = client.post(
            "/club/fmc/share-links",
            data={"csrf_token": csrf_token, "label": "Parents", "expires_hours": "24"},
            follow_redirects=True,
        )
        self.assertEqual(create_link_response.status_code, 200)
        first_html = create_link_response.data.decode("utf-8")
        first_match = re.search(r"https?://[^\"\s]*/club/fmc/share/access/[A-Za-z0-9_-]+", first_html)
        self.assertIsNotNone(first_match, "Link must be visible at creation time")
        created_url = first_match.group(0)
        self.assertNotIn("/club/fmc/club/fmc/", created_url)

        # Revisit the page — the URL must still be retrievable.
        revisit_response = client.get("/club/fmc/share-links")
        self.assertEqual(revisit_response.status_code, 200)
        revisit_html = revisit_response.data.decode("utf-8")
        self.assertIn(created_url, revisit_html)

        # The link still works.
        share_response = client.get(created_url.replace("http://localhost", ""))
        self.assertIn(share_response.status_code, {200, 302})

    def test_share_link_label_with_apostrophe_does_not_break_alpine_filter(self) -> None:
        app = create_app(self.db_path)
        client = app.test_client()

        self._coach_login(client)
        csrf_token = self._csrf_token(client, "/club/fmc/share-links")
        response = client.post(
            "/club/fmc/share-links",
            data={"csrf_token": csrf_token, "label": "Coach's Link", "expires_hours": "24"},
            follow_redirects=True,
        )

        self.assertEqual(response.status_code, 200)
        soup = BeautifulSoup(response.data, "html.parser")
        row = soup.find("tr", attrs={"data-search-label": lambda value: value and "coach's link" in value})
        self.assertIsNotNone(row)
        self.assertEqual(row.get("data-scope-key"), "results_page")
        self.assertEqual(row.get("x-show"), "matches($el.dataset.searchLabel, $el.dataset.scopeKey, $el.dataset.statusKey)")
        connection = connect_test_db(self.db_path)
        try:
            audit_row = connection.execute(
                "SELECT actor_email, metadata_json FROM audit_logs WHERE action = 'share.created' ORDER BY audit_log_id DESC"
            ).fetchone()
        finally:
            connection.close()
        self.assertEqual(audit_row[0], "example@example.com")
        self.assertIn("Coach's Link", audit_row[1])
        self.assertNotIn("token", audit_row[1].lower())

    def test_share_link_parent_access_spreadsheet_group_only(self) -> None:
        app = create_app(self.db_path)
        client = app.test_client()

        self._coach_login(client)
        csrf_token = self._csrf_token(client, "/club/fmc/share-links")
        create_link_response = client.post(
            "/club/fmc/share-links",
            data={
                "csrf_token": csrf_token,
                "label": "11-12 Boys Sheet",
                "expires_hours": "24",
                "share_scope": "spreadsheet_group",
                "allowed_season_id": "29",
                "allowed_gender": "M",
                "allowed_age_group": "11-12",
            },
            follow_redirects=True,
        )
        self.assertEqual(create_link_response.status_code, 200)
        html = create_link_response.data.decode("utf-8")
        match = re.search(r"/club/fmc/share/access/[A-Za-z0-9_-]+", html)
        self.assertIsNotNone(match)
        share_path = match.group(0)

        client.get("/club/fmc/logout")
        share_access_response = client.get(share_path, follow_redirects=False)
        self.assertEqual(share_access_response.status_code, 302)
        self.assertTrue(share_access_response.location.endswith("/club/fmc/spreadsheet"))

        parent_spreadsheet_page = client.get("/club/fmc/spreadsheet")
        self.assertEqual(parent_spreadsheet_page.status_code, 200)
        self.assertIn(b"app-topnav", parent_spreadsheet_page.data)
        self.assertIn(b">Group Times</a>", parent_spreadsheet_page.data)
        self.assertIn(b">Quick Tour</a>", parent_spreadsheet_page.data)
        self.assertNotIn(b">Results</a>", parent_spreadsheet_page.data)
        self.assertNotIn(b">Relays</a>", parent_spreadsheet_page.data)
        self.assertNotIn(b">Upload</a>", parent_spreadsheet_page.data)
        self.assertNotIn(b">Links</a>", parent_spreadsheet_page.data)

        parent_results_page = client.get("/club/fmc/")
        self.assertEqual(parent_results_page.status_code, 403)

        options_response = client.get("/club/fmc/api/v1/reports/group-times/options")
        self.assertEqual(options_response.status_code, 200)
        options_payload = response_data(options_response)
        self.assertEqual(
            options_payload["seasons"],
            [
                {"id": "29:L", "season_id": 29, "course": "L", "label": "2025-2026 Long Course"},
                {"id": "29:Y", "season_id": 29, "course": "Y", "label": "2025-2026 Short Course"},
            ],
        )
        self.assertEqual(options_payload["genders"], [{"value": "M", "label": "Male"}])
        self.assertEqual(options_payload["age_groups"], ["11-12"])
        self.assertNotIn("courses", options_payload)

        spreadsheet_response = client.get("/club/fmc/api/v1/reports/group-times?season_id=29&gender=F&age_group=15-16")
        self.assertEqual(spreadsheet_response.status_code, 200)
        spreadsheet_payload = response_data(spreadsheet_response)
        self.assertEqual(spreadsheet_payload["filters"]["season_id"], 29)
        self.assertEqual(spreadsheet_payload["filters"]["gender"], "M")
        self.assertEqual(spreadsheet_payload["filters"]["age_group"], "11-12")

        forbidden_hy3_page = client.get("/club/fmc/upload/")
        self.assertEqual(forbidden_hy3_page.status_code, 403)

    def test_spreadsheet_group_parent_bar_shows_swimmer_names(self) -> None:
        app = create_app(self.db_path)
        client = app.test_client()

        self._coach_login(client)
        csrf_token = self._csrf_token(client, "/club/fmc/share-links")
        create_link_response = client.post(
            "/club/fmc/share-links",
            data={
                "csrf_token": csrf_token,
                "label": "15-16 Girls Sheet",
                "expires_hours": "24",
                "share_scope": "spreadsheet_group",
                "allowed_season_id": "29",
                "allowed_gender": "F",
                "allowed_age_group": "15-16",
            },
            follow_redirects=True,
        )
        self.assertEqual(create_link_response.status_code, 200)
        html = create_link_response.data.decode("utf-8")
        match = re.search(r"/club/fmc/share/access/[A-Za-z0-9_-]+", html)
        self.assertIsNotNone(match)
        share_path = match.group(0)

        client.get("/club/fmc/logout")
        share_access_response = client.get(share_path, follow_redirects=False)
        self.assertEqual(share_access_response.status_code, 302)

        spreadsheet_page = client.get("/club/fmc/spreadsheet")
        self.assertEqual(spreadsheet_page.status_code, 200)
        self.assertIn(b"Alice Example", spreadsheet_page.data)
        self.assertIn(b"app-topnav", spreadsheet_page.data)
        self.assertIn(b"Alice Example", spreadsheet_page.data)

    def test_share_link_parent_access_spreadsheet_app_only(self) -> None:
        app = create_app(self.db_path)
        client = app.test_client()

        self._coach_login(client)
        csrf_token = self._csrf_token(client, "/club/fmc/share-links")
        create_link_response = client.post(
            "/club/fmc/share-links",
            data={
                "csrf_token": csrf_token,
                "label": "Spreadsheet Access",
                "expires_hours": "24",
                "share_scope": "spreadsheet_all",
            },
            follow_redirects=True,
        )
        self.assertEqual(create_link_response.status_code, 200)
        html = create_link_response.data.decode("utf-8")
        match = re.search(r"/club/fmc/share/access/[A-Za-z0-9_-]+", html)
        self.assertIsNotNone(match)
        share_path = match.group(0)

        client.get("/club/fmc/logout")
        share_access_response = client.get(share_path, follow_redirects=False)
        self.assertEqual(share_access_response.status_code, 302)
        self.assertTrue(share_access_response.location.endswith("/club/fmc/spreadsheet"))

        spreadsheet_page = client.get("/club/fmc/spreadsheet")
        self.assertEqual(spreadsheet_page.status_code, 200)
        self.assertIn(b"app-topnav", spreadsheet_page.data)
        self.assertIn(b">Group Times</a>", spreadsheet_page.data)
        self.assertIn(b">Quick Tour</a>", spreadsheet_page.data)
        self.assertNotIn(b">Results</a>", spreadsheet_page.data)
        self.assertNotIn(b">Relays</a>", spreadsheet_page.data)
        self.assertNotIn(b">Upload</a>", spreadsheet_page.data)
        self.assertNotIn(b">Links</a>", spreadsheet_page.data)

        spreadsheet_options = client.get("/club/fmc/api/v1/reports/group-times/options")
        self.assertEqual(spreadsheet_options.status_code, 200)

        forbidden_results_page = client.get("/club/fmc/")
        self.assertEqual(forbidden_results_page.status_code, 403)

    def test_admin_dashboard_removes_owner_drop_controls(self) -> None:
        admin_email = "owner@example.com"
        admin_password = "OwnerPassword123!"
        login_file = Path(self.tmpdir.name) / "mylogin.txt"
        write_admin_login_file(
            login_file,
            email=admin_email,
            password_hash=generate_password_hash(admin_password),
        )

        previous = os.environ.get("SWIMRESULTS_ADMIN_LOGIN_FILE")
        os.environ["SWIMRESULTS_ADMIN_LOGIN_FILE"] = str(login_file)
        try:
            app = create_app(self.db_path)
            client = app.test_client()

            csrf_token = self._csrf_token(client, "/admin/login")
            login_response = client.post(
                "/admin/login",
                data={"csrf_token": csrf_token, "email": admin_email, "password": admin_password},
                follow_redirects=False,
            )
            self.assertEqual(login_response.status_code, 302)

            admin_page = client.get("/admin/")
            self.assertEqual(admin_page.status_code, 200)
            self.assertNotIn(b"Drop Owner", admin_page.data)
            self.assertNotIn(b"/owner", admin_page.data)
            self.assertIn(b"Manage", admin_page.data)
            soup = BeautifulSoup(admin_page.data, "html.parser")
            self.assertIsNotNone(soup.select_one(".admin-primary-club"))
            self.assertIsNotNone(soup.select_one('a[aria-label="Open FMC Swim group times"]'))
            global_nav_links = {
                str(anchor.get("href"))
                for anchor in soup.select(".topnav-links a[href]")
            }
            self.assertIn("/admin/", global_nav_links)
            self.assertIn("/admin/diagnostics", global_nav_links)
            self.assertIn("/club/fmc/", global_nav_links)
            for href in global_nav_links:
                with self.subTest(href=href):
                    self.assertNotEqual(client.get(href, follow_redirects=False).status_code, 404)
        finally:
            if previous is None:
                os.environ.pop("SWIMRESULTS_ADMIN_LOGIN_FILE", None)
            else:
                os.environ["SWIMRESULTS_ADMIN_LOGIN_FILE"] = previous

    def test_admin_restart_requires_owner_reauthentication_and_fixed_callback(self) -> None:
        admin_email = "restart-owner@example.com"
        admin_password = "OwnerPassword123!"
        login_file = Path(self.tmpdir.name) / "restart-mylogin.txt"
        write_admin_login_file(
            login_file,
            email=admin_email,
            password_hash=generate_password_hash(admin_password),
        )
        previous = os.environ.get("SWIMRESULTS_ADMIN_LOGIN_FILE")
        os.environ["SWIMRESULTS_ADMIN_LOGIN_FILE"] = str(login_file)
        calls: list[str] = []
        try:
            app = create_app(self.db_path)
            app.config["APP_RESTART_REQUESTER"] = lambda: calls.append("restart") or True
            client = app.test_client()
            login_token = self._csrf_token(client, "/admin/login")
            self.assertEqual(
                client.post(
                    "/admin/login",
                    data={
                        "csrf_token": login_token,
                        "email": admin_email,
                        "password": admin_password,
                    },
                ).status_code,
                302,
            )
            token = self._csrf_token(client, "/admin/")
            denied = client.post(
                "/admin/restart",
                data={
                    "csrf_token": token,
                    "password": "wrong-password",
                    "confirmation": "RESTART",
                },
            )
            self.assertEqual(denied.status_code, 403)
            self.assertEqual(calls, [])

            accepted = client.post(
                "/admin/restart",
                data={
                    "csrf_token": token,
                    "password": admin_password,
                    "confirmation": "RESTART",
                },
            )
            self.assertEqual(accepted.status_code, 202)
            self.assertEqual(calls, ["restart"])
        finally:
            if previous is None:
                os.environ.pop("SWIMRESULTS_ADMIN_LOGIN_FILE", None)
            else:
                os.environ["SWIMRESULTS_ADMIN_LOGIN_FILE"] = previous

    def test_owner_can_create_edit_clubs_and_review_diagnostics_and_crashes(self) -> None:
        admin_email = "control-owner@example.com"
        admin_password = "OwnerPassword123!"
        login_file = Path(self.tmpdir.name) / "control-mylogin.txt"
        write_admin_login_file(
            login_file,
            email=admin_email,
            password_hash=generate_password_hash(admin_password),
        )

        previous = os.environ.get("SWIMRESULTS_ADMIN_LOGIN_FILE")
        os.environ["SWIMRESULTS_ADMIN_LOGIN_FILE"] = str(login_file)
        try:
            app = create_app(self.db_path)
            from swimresults.platform.club_routing import TenantRoutes

            @TenantRoutes(app).get("/_test/forced-crash")
            def forced_crash() -> None:
                raise RuntimeError("forced diagnostics crash")

            client = app.test_client()
            csrf_token = self._csrf_token(client, "/admin/login")
            login_response = client.post(
                "/admin/login",
                data={"csrf_token": csrf_token, "email": admin_email, "password": admin_password},
            )
            self.assertEqual(login_response.status_code, 302)

            admin_page = client.get("/admin/")
            self.assertEqual(admin_page.status_code, 200)
            self.assertIn(b"New Club", admin_page.data)
            self.assertIn(b"Diagnostics", admin_page.data)

            csrf_token = self._csrf_token(client, "/admin/clubs/new")
            create_response = client.post(
                "/admin/clubs",
                data={
                    "csrf_token": csrf_token,
                    "display_name": "Lake View Aquatics",
                    "slug": "Lake-View",
                    "team_codes": "LVA, ILLVA",
                    "coach_email_domains": "lakeview.example.org",
                },
            )
            self.assertEqual(create_response.status_code, 302)
            self.assertEqual(client.get("/club/lake_view/").status_code, 200)

            csrf_token = self._csrf_token(client, "/admin/clubs/lake_view/edit")
            update_response = client.post(
                "/admin/clubs/lake_view",
                data={
                    "csrf_token": csrf_token,
                    "display_name": "Lakeside Aquatics",
                    "slug": "lakeside",
                    "team_codes": "LSA",
                    "coach_email_domains": "lakeside.example.org",
                },
            )
            self.assertEqual(update_response.status_code, 302)
            self.assertEqual(client.get("/club/lakeside/").status_code, 200)
            self.assertEqual(client.get("/club/lake_view/login").status_code, 404)
            signup_page = app.test_client().get("/club/lakeside/signup")
            self.assertEqual(signup_page.status_code, 200)
            self.assertIn(b"@lakeside.example.org", signup_page.data)

            crash_response = client.get("/club/fmc/_test/forced-crash")
            self.assertEqual(crash_response.status_code, 500)
            self.assertIn(b"Request ID", crash_response.data)
            self.assertTrue(crash_response.headers.get("X-Request-ID"))
            self.assertNotIn("swimresults_runtime_metrics", app.extensions)

            diagnostics = client.get("/admin/diagnostics")
            self.assertEqual(diagnostics.status_code, 200)
            self.assertIn("swimresults_runtime_metrics", app.extensions)
            self.assertIn(b"Audit &amp; Crash Log", diagnostics.data)
            self.assertIn(b"club.created", diagnostics.data)
            self.assertIn(b"club.updated", diagnostics.data)
            self.assertIn(b"application.crash", diagnostics.data)
            self.assertIn(b"Lakeside Aquatics", diagnostics.data)
            self.assertIn(b"Avg response", diagnostics.data)
            self.assertIn(b"App CPU (one core)", diagnostics.data)
            self.assertIn(b"Process memory", diagnostics.data)
            self.assertIn(b"diagnostics.js", diagnostics.data)
            self.assertIn(b'data-metrics-url="/admin/diagnostics/metrics"', diagnostics.data)

            live_metrics = client.get("/admin/diagnostics/metrics")
            self.assertEqual(live_metrics.status_code, 200)
            self.assertEqual(live_metrics.headers.get("Cache-Control"), "no-store")
            self.assertGreaterEqual(live_metrics.json["cpu_percent"], 0)
            self.assertGreaterEqual(live_metrics.json["cpu_time_ms"], 0)
            self.assertGreaterEqual(live_metrics.json["sample_interval_ms"], 0)
            self.assertGreater(live_metrics.json["memory_bytes"], 0)
            self.assertNotIn("average_response_ms", live_metrics.json)

            connection = connect_test_db(self.db_path)
            connection.row_factory = sqlite3.Row
            try:
                club = connection.execute(
                    "SELECT slug, namespace_slug, display_name, team_codes, coach_email_domains FROM clubs WHERE slug = 'lakeside'"
                ).fetchone()
                actions = {
                    row["action"]
                    for row in connection.execute(
                        "SELECT action FROM audit_logs"
                    ).fetchall()
                }
                crash = connection.execute(
                    "SELECT exception_type, traceback_text, ip_address, actor_email FROM audit_logs WHERE action = 'application.crash'"
                ).fetchone()
                new_club_swimmer_count = connection.execute(
                    "SELECT COUNT(*) FROM main.club_athletes WHERE club_id=(SELECT club_id FROM clubs WHERE namespace_slug='lake_view')"
                ).fetchone()[0]
            finally:
                connection.close()

            self.assertEqual(
                dict(club),
                {
                    "slug": "lakeside",
                    "namespace_slug": "lake_view",
                    "display_name": "Lakeside Aquatics",
                    "team_codes": "LSA",
                    "coach_email_domains": "lakeside.example.org",
                },
            )
            self.assertTrue({"auth.admin_login", "club.created", "club.updated", "application.crash"}.issubset(actions))
            self.assertEqual(crash["exception_type"], "RuntimeError")
            self.assertIn("forced diagnostics crash", crash["traceback_text"])
            self.assertEqual(crash["ip_address"], "127.0.0.1")
            self.assertEqual(crash["actor_email"], admin_email)
            self.assertEqual(new_club_swimmer_count, 0)
        finally:
            if previous is None:
                os.environ.pop("SWIMRESULTS_ADMIN_LOGIN_FILE", None)
            else:
                os.environ["SWIMRESULTS_ADMIN_LOGIN_FILE"] = previous

    def test_owner_can_delete_non_primary_club_and_retain_meet_data(self) -> None:
        admin_email = "delete-owner@example.com"
        admin_password = "DeleteOwner123!"
        login_file = Path(self.tmpdir.name) / "delete-mylogin.txt"
        write_admin_login_file(
            login_file,
            email=admin_email,
            password_hash=generate_password_hash(admin_password),
        )
        previous = os.environ.get("SWIMRESULTS_ADMIN_LOGIN_FILE")
        os.environ["SWIMRESULTS_ADMIN_LOGIN_FILE"] = str(login_file)
        try:
            app = create_app(self.db_path)
            client = app.test_client()
            csrf_token = self._csrf_token(client, "/admin/login")
            self.assertEqual(
                client.post(
                    "/admin/login",
                    data={"csrf_token": csrf_token, "email": admin_email, "password": admin_password},
                ).status_code,
                302,
            )
            csrf_token = self._csrf_token(client, "/admin/clubs/new")
            self.assertEqual(
                client.post(
                    "/admin/clubs",
                    data={
                        "csrf_token": csrf_token,
                        "display_name": "Delete Me Aquatics",
                        "slug": "delete_me",
                        "team_codes": "DMA",
                        "coach_email_domains": "delete.example.org",
                    },
                ).status_code,
                302,
            )
            insert_coach_account(
                self.db_path,
                email="coach@delete.example.org",
                password_hash=generate_password_hash("CoachDelete123!"),
                club_slug="delete_me",
                is_active=1,
            )
            connection = connect_test_db(self.db_path)
            try:
                account_id = int(connection.execute(
                    "SELECT coach_account_id FROM coach_accounts WHERE club_slug = 'delete_me'"
                ).fetchone()[0])
                connection.execute(
                    "INSERT INTO coach_password_resets (coach_account_id, token_hash, created_at, expires_at) VALUES (?, 'delete-reset', '2026-08-01T00:00:00+00:00', '2026-08-01T01:00:00+00:00')",
                    (account_id,),
                )
                connection.execute(
                    "INSERT INTO coach_email_verifications (coach_account_id, token_hash, created_at, expires_at) VALUES (?, 'delete-verify', '2026-08-01T00:00:00+00:00', '2026-08-02T00:00:00+00:00')",
                    (account_id,),
                )
                connection.execute(
                    "INSERT INTO main.club_athletes(club_id,swimmer_id,name,gender,hometown,swimmer_age,roster_page,roster_url,swimmer_url,last_seen_at,last_synced_at,last_error,usaswimming_id,athlete_id) SELECT (SELECT club_id FROM clubs WHERE slug='delete_me'), "
                    "swimmer_id,name,gender,hometown,swimmer_age,roster_page,roster_url,swimmer_url,last_seen_at,last_synced_at,last_error,usaswimming_id,athlete_id "
                    "FROM main.club_athletes WHERE club_id=(SELECT club_id FROM clubs WHERE slug='fmc') AND swimmer_id=1"
                )
                connection.commit()
            finally:
                connection.close()

            edit_csrf = self._csrf_token(client, "/admin/clubs/delete_me/edit")
            bad_confirmation = client.post(
                "/admin/clubs/delete_me/delete",
                data={"csrf_token": edit_csrf, "confirm_name": "Delete Me"},
            )
            self.assertEqual(bad_confirmation.status_code, 400)
            delete_response = client.post(
                "/admin/clubs/delete_me/delete",
                data={"csrf_token": edit_csrf, "confirm_name": "Delete Me Aquatics"},
                follow_redirects=False,
            )
            self.assertEqual(delete_response.status_code, 302)
            self.assertEqual(client.get("/club/delete_me/").status_code, 404)

            primary_csrf = self._csrf_token(client, "/admin/clubs/fmc/edit")
            primary_delete = client.post(
                "/admin/clubs/fmc/delete",
                data={"csrf_token": primary_csrf, "confirm_name": "FMC Swim"},
            )
            self.assertEqual(primary_delete.status_code, 400)

            connection = connect_test_db(self.db_path)
            try:
                counts = (
                    connection.execute("SELECT COUNT(*) FROM clubs WHERE slug = 'delete_me' AND retired_at IS NULL").fetchone()[0],
                    connection.execute("SELECT COUNT(*) FROM coach_accounts WHERE club_slug = 'delete_me'").fetchone()[0],
                    connection.execute("SELECT COUNT(*) FROM coach_password_resets WHERE coach_account_id = ?", (account_id,)).fetchone()[0],
                    connection.execute("SELECT COUNT(*) FROM coach_email_verifications WHERE coach_account_id = ?", (account_id,)).fetchone()[0],
                    connection.execute("SELECT COUNT(*) FROM main.club_athletes WHERE club_id=(SELECT club_id FROM clubs WHERE namespace_slug='delete_me')").fetchone()[0],
                )
            finally:
                connection.close()
            self.assertEqual(counts, (0, 0, 0, 0, 1))
        finally:
            if previous is None:
                os.environ.pop("SWIMRESULTS_ADMIN_LOGIN_FILE", None)
            else:
                os.environ["SWIMRESULTS_ADMIN_LOGIN_FILE"] = previous

    def test_club_admin_cannot_enter_global_admin_console(self) -> None:
        admin_email = "diagnostics-admin@fmcaquatic.com"
        admin_password = "DiagnosticsAdmin123!"
        insert_coach_account(
            self.db_path,
            email=admin_email,
            password_hash=generate_password_hash(admin_password),
            club_slug="fmc",
            is_active=1,
            role="admin",
        )
        app = create_app(self.db_path)
        client = app.test_client()

        csrf_token = self._csrf_token(client, "/admin/login")
        login_response = client.post(
            "/admin/login",
            data={"csrf_token": csrf_token, "email": admin_email, "password": admin_password},
        )
        self.assertEqual(login_response.status_code, 200)
        self.assertIn(b"Invalid admin credentials", login_response.data)

        self._coach_login_custom(client, club_slug="fmc", email=admin_email, password=admin_password)
        self.assertEqual(client.get("/club/fmc/manage").status_code, 200)
        self.assertEqual(client.get("/club/rise/api/v1/athletes").status_code, 403)
        diagnostics = client.get("/admin/diagnostics", follow_redirects=False)
        self.assertEqual(diagnostics.status_code, 302)
        self.assertIn("/admin/login", diagnostics.headers.get("Location", ""))
        live_metrics = client.get("/admin/diagnostics/metrics", follow_redirects=False)
        self.assertEqual(live_metrics.status_code, 302)
        self.assertIn("/admin/login", live_metrics.headers.get("Location", ""))
        self.assertEqual(client.get("/club/fmc/api/v1/athletes").status_code, 200)

    def test_club_manage_requires_admin_and_scopes_writes_to_current_club(self) -> None:
        manager_email = "manager@fmcaquatic.com"
        manager_password = "ManagerPassword123!"
        insert_coach_account(
            self.db_path,
            email=manager_email,
            password_hash=generate_password_hash(manager_password),
            club_slug="fmc",
            is_active=1,
            role="admin",
        )
        insert_coach_account(
            self.db_path,
            email="pending_fmc@fmcaquatic.com",
            password_hash=generate_password_hash("Pending123!"),
            club_slug="fmc",
            is_active=0,
            approved_at=None,
            role="coach",
            email_verified_at="2026-07-31T00:00:00+00:00",
        )
        insert_coach_account(
            self.db_path,
            email="pending_rise@riseaquaticclub.com",
            password_hash=generate_password_hash("Pending456!"),
            club_slug="rise",
            is_active=0,
            approved_at=None,
            role="coach",
            email_verified_at="2026-07-31T00:00:00+00:00",
        )
        insert_coach_account(
            self.db_path,
            email="active_fmc@fmcaquatic.com",
            password_hash=generate_password_hash("Active123!"),
            club_slug="fmc",
            is_active=1,
            role="coach",
        )
        insert_coach_account(
            self.db_path,
            email="unverified_fmc@fmcaquatic.com",
            password_hash=generate_password_hash("Unverified123!"),
            club_slug="fmc",
            is_active=0,
            approved_at=None,
            role="coach",
        )

        connection = connect_test_db(self.db_path)
        try:
            fmc_id = connection.execute(
                "SELECT coach_account_id FROM coach_accounts WHERE email = ? AND club_slug = ?",
                ("pending_fmc@fmcaquatic.com", "fmc"),
            ).fetchone()[0]
            rise_id = connection.execute(
                "SELECT coach_account_id FROM coach_accounts WHERE email = ? AND club_slug = ?",
                ("pending_rise@riseaquaticclub.com", "rise"),
            ).fetchone()[0]
            active_fmc_id = connection.execute(
                "SELECT coach_account_id FROM coach_accounts WHERE email = ? AND club_slug = ?",
                ("active_fmc@fmcaquatic.com", "fmc"),
            ).fetchone()[0]
            unverified_fmc_id = connection.execute(
                "SELECT coach_account_id FROM coach_accounts WHERE email = ? AND club_slug = ?",
                ("unverified_fmc@fmcaquatic.com", "fmc"),
            ).fetchone()[0]
        finally:
            connection.close()

        app = create_app(self.db_path)
        client = app.test_client()

        self._coach_login(client)
        non_admin_manage = client.get("/club/fmc/manage")
        self.assertEqual(non_admin_manage.status_code, 403)

        client.get("/club/fmc/logout")
        self._coach_login_custom(client, club_slug="fmc", email=manager_email, password=manager_password)

        manage_page = client.get("/club/fmc/manage")
        self.assertEqual(manage_page.status_code, 200)
        self.assertIn(b"pending_fmc@fmcaquatic.com", manage_page.data)
        self.assertNotIn(b"pending_rise@riseaquaticclub.com", manage_page.data)
        self.assertNotIn(b"unverified_fmc@fmcaquatic.com", manage_page.data)

        csrf_token = self._csrf_token(client, "/club/fmc/roster")
        unverified_approve = client.post(
            f"/club/fmc/manage/coaches/{unverified_fmc_id}/approve",
            data={"csrf_token": csrf_token},
            follow_redirects=False,
        )
        self.assertEqual(unverified_approve.status_code, 400)

        csrf_token = self._csrf_token(client, "/club/fmc/roster")
        approve_response = client.post(
            f"/club/fmc/manage/coaches/{fmc_id}/approve",
            data={"csrf_token": csrf_token},
            follow_redirects=False,
        )
        self.assertEqual(approve_response.status_code, 302)
        self.assertEqual(approve_response.headers["Location"], "/club/fmc/manage?section=coaches")

        csrf_token = self._csrf_token(client, "/club/fmc/manage")
        cross_club_attempt = client.post(
            f"/club/fmc/manage/coaches/{rise_id}/approve",
            data={"csrf_token": csrf_token},
            follow_redirects=False,
        )
        self.assertEqual(cross_club_attempt.status_code, 403)

        csrf_token = self._csrf_token(client, "/club/fmc/manage")
        remove_response = client.post(
            f"/club/fmc/manage/coaches/{active_fmc_id}/remove",
            data={"csrf_token": csrf_token},
            follow_redirects=False,
        )
        self.assertEqual(remove_response.status_code, 302)
        self.assertEqual(remove_response.headers["Location"], "/club/fmc/manage?section=coaches")

        connection = connect_test_db(self.db_path)
        try:
            row = connection.execute(
                "SELECT coach_account_id FROM coach_accounts WHERE coach_account_id = ?",
                (active_fmc_id,),
            ).fetchone()
        finally:
            connection.close()
        self.assertIsNone(row)

    def test_club_manage_account_deletion_removes_verification_tokens(self) -> None:
        manager_email = "verification-manager@fmcaquatic.com"
        manager_password = "VerificationManager123!"
        insert_coach_account(
            self.db_path,
            email=manager_email,
            password_hash=generate_password_hash(manager_password),
            club_slug="fmc",
            is_active=1,
            role="admin",
        )
        for email, is_active, approved_at in (
            ("pending-delete@fmcaquatic.com", 0, None),
            ("active-delete@fmcaquatic.com", 1, "2026-07-31T00:00:00+00:00"),
        ):
            insert_coach_account(
                self.db_path,
                email=email,
                password_hash=generate_password_hash("DeleteMe123!"),
                club_slug="fmc",
                is_active=is_active,
                approved_at=approved_at,
                role="coach",
            )

        connection = connect_test_db(self.db_path)
        try:
            accounts = {
                row[1]: int(row[0])
                for row in connection.execute(
                    """
                    SELECT coach_account_id, email
                    FROM coach_accounts
                    WHERE email IN (?, ?)
                    """,
                    ("pending-delete@fmcaquatic.com", "active-delete@fmcaquatic.com"),
                ).fetchall()
            }
            connection.executemany(
                """
                INSERT INTO coach_email_verifications (
                    coach_account_id, token_hash, created_at, expires_at
                ) VALUES (?, ?, ?, ?)
                """,
                [
                    (
                        account_id,
                        f"verification-{account_id}",
                        "2026-07-31T00:00:00+00:00",
                        "2026-08-01T00:00:00+00:00",
                    )
                    for account_id in accounts.values()
                ],
            )
            connection.commit()
        finally:
            connection.close()

        app = create_app(self.db_path)
        client = app.test_client()
        self._coach_login_custom(
            client,
            club_slug="fmc",
            email=manager_email,
            password=manager_password,
        )

        for email, action in (
            ("pending-delete@fmcaquatic.com", "deny"),
            ("active-delete@fmcaquatic.com", "remove"),
        ):
            csrf_token = self._csrf_token(client, "/club/fmc/manage")
            response = client.post(
                f"/club/fmc/manage/coaches/{accounts[email]}/{action}",
                data={"csrf_token": csrf_token},
                follow_redirects=False,
            )
            self.assertEqual(response.status_code, 302)

        connection = connect_test_db(self.db_path)
        try:
            account_count = connection.execute(
                "SELECT COUNT(*) FROM coach_accounts WHERE coach_account_id IN (?, ?)",
                tuple(accounts.values()),
            ).fetchone()[0]
            verification_count = connection.execute(
                "SELECT COUNT(*) FROM coach_email_verifications WHERE coach_account_id IN (?, ?)",
                tuple(accounts.values()),
            ).fetchone()[0]
        finally:
            connection.close()
        self.assertEqual((account_count, verification_count), (0, 0))

    def test_club_manage_roster_import_creates_missing_profiles(self) -> None:
        manager_email = "manager@fmcaquatic.com"
        manager_password = "ManagerPassword123!"
        insert_coach_account(
            self.db_path,
            email=manager_email,
            password_hash=generate_password_hash(manager_password),
            club_slug="fmc",
            is_active=1,
            role="admin",
        )
        app = create_app(self.db_path)
        client = app.test_client()
        self._coach_login_custom(client, club_slug="fmc", email=manager_email, password=manager_password)

        csrf_token = self._csrf_token(client, "/club/fmc/manage")
        csv_body = "\n".join(
            [
                "Age,Birthday,Gender,ID Card #,Memb. First Name,Memb. Last Name,Roster",
                "15,05/01/2010,F,ALICE123456789,Alice,Example,Senior",
                "12,08/06/2013,M,NEW1234567890,New,Swimmer,11 and 12 Red",
                "53,01/01/1991,M,,Jamie,Example,Coaches",
            ]
        )
        response = client.post(
            "/club/fmc/roster/import",
            data={
                "csrf_token": csrf_token,
                "roster_file": (io.BytesIO(csv_body.encode("utf-8")), "roster.csv"),
            },
            content_type="multipart/form-data",
            follow_redirects=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"1 created", response.data)
        self.assertIn(b"1 updated", response.data)

        connection = connect_test_db(self.db_path)
        connection.row_factory = sqlite3.Row
        try:
            alice = connection.execute(
                "SELECT swimmer_id, usaswimming_id FROM swimmers WHERE name = ?",
                ("Alice Example",),
            ).fetchone()
            new_swimmer = connection.execute(
                "SELECT name, gender, swimmer_age, usaswimming_id FROM swimmers WHERE usaswimming_id = ?",
                ("NEW1234567890",),
            ).fetchone()
            coach_row = connection.execute(
                "SELECT swimmer_id FROM swimmers WHERE name = ?",
                ("Jamie Example",),
            ).fetchone()
            audit_row = connection.execute(
                "SELECT actor_email, metadata_json FROM audit_logs WHERE action = 'member.roster_import'"
            ).fetchone()
        finally:
            connection.close()

        self.assertEqual(alice["usaswimming_id"], "ALICE123456789")
        self.assertEqual(dict(new_swimmer), {
            "name": "New Swimmer",
            "gender": "M",
            "swimmer_age": age_on_date("2013-08-06", age_day()),
            "usaswimming_id": "NEW1234567890",
        })
        self.assertIsNone(coach_row)
        self.assertEqual(audit_row["actor_email"], manager_email)
        self.assertIn('"created_profiles":1', audit_row["metadata_json"])

    def test_roster_import_rejects_missing_usa_id(self) -> None:
        manager_email = "provisional-manager@fmcaquatic.com"
        manager_password = "ProvisionalManager123!"
        insert_coach_account(
            self.db_path,
            email=manager_email,
            password_hash=generate_password_hash(manager_password),
            club_slug="fmc",
            is_active=1,
            role="admin",
        )
        app = create_app(self.db_path)
        client = app.test_client()
        self._coach_login_custom(client, club_slug="fmc", email=manager_email, password=manager_password)
        csrf_token = self._csrf_token(client, "/club/fmc/roster")
        csv_body = "\n".join(
            [
                "Age,Birthday,Gender,ID Card #,Memb. First Name,Memb. Last Name,Roster",
                "13,04/11/2013,F,,Taylor,Provisional,Senior",
            ]
        )
        response = client.post(
            "/club/fmc/roster/import",
            data={
                "csrf_token": csrf_token,
                "roster_file": (io.BytesIO(csv_body.encode("utf-8")), "roster.csv"),
            },
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"USA Swimming ID", response.data)
        connection = connect_test_db(self.db_path)
        row = connection.execute(
            """
            SELECT s.usaswimming_id, p.birth_date
            FROM swimmers s
            JOIN swimmer_identity_profiles p ON p.swimmer_id = s.swimmer_id
            WHERE s.name = 'Taylor Provisional'
            """
        ).fetchone()
        connection.close()
        self.assertIsNone(row)

    def test_roster_import_updates_name_for_same_usa_id_without_conflict(self) -> None:
        manager_email = "identity-manager@fmcaquatic.com"
        manager_password = "IdentityManager123!"
        insert_coach_account(
            self.db_path,
            email=manager_email,
            password_hash=generate_password_hash(manager_password),
            club_slug="fmc",
            is_active=1,
            role="admin",
        )
        app = create_app(self.db_path)
        client = app.test_client()
        self._coach_login_custom(client, club_slug="fmc", email=manager_email, password=manager_password)

        for first_name in ("Pinpoint", "Precise"):
            csrf_token = self._csrf_token(client, "/club/fmc/roster")
            csv_body = "\n".join(
                [
                    "First Name,Last Name,DOB,Gender,USA Swimming ID",
                    f"{first_name},Import,2013-02-03,F,PINPOINT123456",
                ]
            )
            response = client.post(
                "/club/fmc/roster/import",
                data={
                    "csrf_token": csrf_token,
                    "roster_file": (io.BytesIO(csv_body.encode("utf-8")), f"{first_name.lower()}.csv"),
                },
                content_type="multipart/form-data",
                follow_redirects=True,
            )
            self.assertEqual(response.status_code, 200)

        self.assertIn(b"1 updated", response.data)
        self.assertNotIn(b"conflicts with the existing swimmer identity", response.data)
        connection = connect_test_db(self.db_path)
        connection.row_factory = sqlite3.Row
        swimmer = connection.execute(
            """
            SELECT s.name, s.usaswimming_id, p.first_name, p.last_name, p.birth_date
            FROM swimmers s
            JOIN swimmer_identity_profiles p ON p.swimmer_id = s.swimmer_id
            WHERE s.usaswimming_id = 'PINPOINT123456'
            """
        ).fetchone()
        connection.close()
        self.assertEqual(
            dict(swimmer),
            {
                "name": "Precise Import",
                "usaswimming_id": "PINPOINT123456",
                "first_name": "Precise",
                "last_name": "Import",
                "birth_date": "2013-02-03",
            },
        )

    def test_roster_import_same_id_still_rejects_dob_or_gender_conflict(self) -> None:
        manager_email = "conflict-manager@fmcaquatic.com"
        manager_password = "ConflictManager123!"
        insert_coach_account(
            self.db_path,
            email=manager_email,
            password_hash=generate_password_hash(manager_password),
            club_slug="fmc",
            is_active=1,
            role="admin",
        )
        app = create_app(self.db_path)
        client = app.test_client()
        self._coach_login_custom(client, club_slug="fmc", email=manager_email, password=manager_password)

        def import_identity(*, birthday: str, gender: str) -> Any:
            csrf_token = self._csrf_token(client, "/club/fmc/roster")
            csv_body = "\n".join(
                [
                    "First Name,Last Name,DOB,Gender,USA Swimming ID",
                    f"Pinpoint,Conflict,{birthday},{gender},CONFLICT123456",
                ]
            )
            return client.post(
                "/club/fmc/roster/import",
                data={
                    "csrf_token": csrf_token,
                    "roster_file": (io.BytesIO(csv_body.encode("utf-8")), "conflict.csv"),
                },
                content_type="multipart/form-data",
                follow_redirects=True,
            )

        first_response = import_identity(birthday="2013-02-03", gender="F")
        self.assertIn(b"1 created", first_response.data)
        conflict_response = import_identity(birthday="2012-02-03", gender="M")
        self.assertIn(b"USA Swimming ID CONFLICT123456 conflicts with the existing swimmer identity", conflict_response.data)

        connection = connect_test_db(self.db_path)
        connection.row_factory = sqlite3.Row
        swimmer = connection.execute(
            """
            SELECT s.name, s.gender, p.birth_date
            FROM swimmers s
            JOIN swimmer_identity_profiles p ON p.swimmer_id = s.swimmer_id
            WHERE s.usaswimming_id = 'CONFLICT123456'
            """
        ).fetchone()
        connection.close()
        self.assertEqual(dict(swimmer), {"name": "Pinpoint Conflict", "gender": "F", "birth_date": "2013-02-03"})

    def test_roster_supports_manual_swimmer_creation_and_editing(self) -> None:
        manager_email = "roster-manager@fmcaquatic.com"
        manager_password = "RosterManager123!"
        insert_coach_account(
            self.db_path,
            email=manager_email,
            password_hash=generate_password_hash(manager_password),
            club_slug="fmc",
            is_active=1,
            role="admin",
        )
        self._configure_roster()
        app = create_app(self.db_path)
        client = app.test_client()
        self._coach_login_custom(client, club_slug="fmc", email=manager_email, password=manager_password)
        csrf_token = self._csrf_token(client, "/club/fmc/roster")

        create_response = client.post(
            "/club/fmc/roster/swimmers",
            data={
                "csrf_token": csrf_token,
                "first_name": "Jordan",
                "last_name": "Manual",
                "preferred_name": "",
                "gender": "M",
                "birth_date": "2014-10-01",
                "usaswimming_id": "JORDAN12345678",
            },
            follow_redirects=True,
        )
        self.assertEqual(create_response.status_code, 200)
        self.assertIn(b"Swimmer added", create_response.data)
        connection = connect_test_db(self.db_path)
        connection.row_factory = sqlite3.Row
        row = connection.execute(
            "SELECT swimmer_id, swimmer_url, usaswimming_id FROM swimmers WHERE name = 'Jordan Manual'"
        ).fetchone()
        self.assertIsNotNone(row)
        swimmer_id = int(row["swimmer_id"])
        self.assertTrue(str(row["swimmer_url"]).startswith("manual://"))
        self.assertEqual(row["usaswimming_id"], "JORDAN12345678")
        connection.close()

        update_response = client.post(
            f"/club/fmc/roster/swimmers/{swimmer_id}",
            data={
                "csrf_token": csrf_token,
                "first_name": "Jordan",
                "last_name": "Manual",
                "preferred_name": "Jordy",
                "gender": "M",
                "birth_date": "2014-10-01",
                "usaswimming_id": "JORDAN12345679",
            },
            follow_redirects=True,
        )
        self.assertEqual(update_response.status_code, 200)
        self.assertIn(b"Swimmer updated", update_response.data)
        connection = connect_test_db(self.db_path)
        updated = connection.execute(
            "SELECT name, usaswimming_id FROM swimmers WHERE swimmer_id = ?",
            (swimmer_id,),
        ).fetchone()
        connection.close()
        self.assertEqual(updated, ("Jordy Manual", "JORDAN12345679"))

        hy3_connection = connect_test_db(self.hy3_db_path)
        hy3_connection.execute(
            """
            INSERT INTO import_identities (
                member_key, usaswimming_id, club_swimmer_id, athlete_name, gender,
                last_name, first_name, preferred_name, middle_initial, dob,
                latest_age, latest_team_code, last_imported_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                f"FMC-{swimmer_id}", "JORDAN12345679", swimmer_id, "Jordy Manual", "M",
                "Manual", "Jordan", "Jordy", "", "2014-10-01", 11, "FMC",
                "2026-08-05T00:00:00+00:00",
            ),
        )
        hy3_connection.commit()
        hy3_connection.close()

        remove_response = client.post(
            f"/club/fmc/roster/swimmers/{swimmer_id}/remove",
            data={"csrf_token": csrf_token},
            follow_redirects=True,
        )
        self.assertEqual(remove_response.status_code, 200)
        self.assertIn(b"Swimmer removed from the current roster", remove_response.data)
        connection = connect_test_db(self.db_path)
        roster_memberships = connection.execute(
            """
            SELECT COUNT(*)
            FROM team_roster_members m
            WHERE m.swimmer_id = ?
            """,
            (swimmer_id,),
        ).fetchone()
        identity = connection.execute(
            "SELECT name, usaswimming_id FROM swimmers WHERE swimmer_id = ?",
            (swimmer_id,),
        ).fetchone()
        connection.close()
        self.assertEqual(roster_memberships[0], 0)
        self.assertEqual(identity, ("Jordy Manual", "JORDAN12345679"))
        hy3_connection = connect_test_db(self.hy3_db_path)
        hy3_link = hy3_connection.execute(
            "SELECT club_swimmer_id, athlete_name FROM import_identities WHERE member_key = ?",
            (f"FMC-{swimmer_id}",),
        ).fetchone()
        hy3_connection.close()
        self.assertEqual(hy3_link, (swimmer_id, "Jordy Manual"))
        self.assertEqual(
            client.post(
                f"/club/fmc/roster/swimmers/{swimmer_id}/delete",
                data={"csrf_token": csrf_token},
            ).status_code,
            404,
        )

    def test_roster_table_and_bulk_remove_selected_swimmers(self) -> None:
        manager_email = "bulk-roster@fmcaquatic.com"
        manager_password = "BulkRoster123!"
        insert_coach_account(
            self.db_path,
            email=manager_email,
            password_hash=generate_password_hash(manager_password),
            club_slug="fmc",
            is_active=1,
            role="admin",
        )
        self._configure_roster()
        app = create_app(self.db_path)
        client = app.test_client()
        self._coach_login_custom(client, club_slug="fmc", email=manager_email, password=manager_password)
        csrf_token = self._csrf_token(client, "/club/fmc/roster")
        for first_name, usas_id in (("First", "BULKONE1234567"), ("Second", "BULKTWO1234567")):
            create_response = client.post(
                "/club/fmc/roster/swimmers",
                data={
                    "csrf_token": csrf_token,
                    "first_name": first_name,
                    "last_name": "Bulk",
                    "preferred_name": "",
                    "gender": "F",
                    "birth_date": "2013-01-01",
                    "usaswimming_id": usas_id,
                },
                follow_redirects=False,
            )
            self.assertEqual(create_response.status_code, 302)
        connection = connect_test_db(self.db_path)
        selected_ids = [
            row[0]
            for row in connection.execute(
                "SELECT swimmer_id FROM swimmers WHERE usaswimming_id IN ('BULKONE1234567', 'BULKTWO1234567') ORDER BY swimmer_id"
            ).fetchall()
        ]
        connection.close()
        self.assertEqual(len(selected_ids), 2)
        roster_response = client.get("/club/fmc/roster")
        self.assertEqual(roster_response.status_code, 200)
        soup = BeautifulSoup(roster_response.data, "html.parser")
        self.assertIsNotNone(soup.select_one(".roster-customizer"))
        self.assertEqual(
            [heading.get_text(" ", strip=True) for heading in soup.select(".roster-table thead th")],
            ["", "Name", "Date of birth", "USA Swimming ID", ""],
        )
        self.assertIsNotNone(soup.select_one(".roster-gender-filter"))
        self.assertIsNotNone(soup.select_one(".roster-age-filter"))
        self.assertIsNone(soup.select_one(".roster-context-field"))
        self.assertIsNone(soup.select_one(".roster-table-footer"))
        self.assertIsNotNone(soup.select_one("#import-roster-dialog"))
        self.assertIn("Import roster", roster_response.get_data(as_text=True))
        self.assertEqual(
            [button.get_text(" ", strip=True) for button in soup.select(".roster-gender-filter button")],
            ["All", "Male", "Female"],
        )
        self.assertEqual(len(soup.select(".roster-table .table-sort-button")), 3)
        self.assertIsNotNone(soup.select_one('form[action$="/roster/swimmers/remove-selected"]'))
        self.assertIsNone(soup.select_one(".roster-pagination"))
        self.assertIsNone(soup.select_one(".roster-page-size"))
        self.assertNotIn("Table customizer", roster_response.get_data(as_text=True))
        self.assertNotIn("Roster view", roster_response.get_data(as_text=True))

        self.assertEqual(
            client.post(
                "/club/fmc/roster/swimmers/remove-selected",
                data={"swimmer_id": [str(value) for value in selected_ids]},
            ).status_code,
            400,
        )
        remove_response = client.post(
            "/club/fmc/roster/swimmers/remove-selected",
            data={"csrf_token": csrf_token, "swimmer_id": [str(value) for value in selected_ids]},
            follow_redirects=True,
        )
        self.assertEqual(remove_response.status_code, 200)
        self.assertIn(b"2 swimmers removed from the current roster", remove_response.data)

        connection = connect_test_db(self.db_path)
        remaining_ids = {
            row[0]
            for row in connection.execute(
                """
                SELECT member.swimmer_id
                FROM team_roster_members member
                WHERE member.swimmer_id IN (?, ?)
                """,
                tuple(selected_ids),
            ).fetchall()
        }
        audit = connection.execute(
            "SELECT action, metadata_json FROM audit_logs WHERE action = 'member.roster_bulk_removed' ORDER BY audit_log_id DESC LIMIT 1"
        ).fetchone()
        connection.close()
        self.assertEqual(remaining_ids, set())
        self.assertEqual(audit[0], "member.roster_bulk_removed")
        metadata = json.loads(audit[1])
        self.assertEqual([int(value) for value in metadata["swimmer_ids"]], selected_ids)
        self.assertEqual(metadata["swimmer_names"], ["First Bulk", "Second Bulk"])

    def test_roster_selection_does_not_depend_on_meet_management_permission(self) -> None:
        coach_email = "roster-only@fmcaquatic.com"
        coach_password = "RosterOnly123!"
        insert_coach_account(
            self.db_path,
            email=coach_email,
            password_hash=generate_password_hash(coach_password),
            club_slug="fmc",
            is_active=1,
            role="coach",
            scope_can_manage_meets=0,
        )
        self._configure_roster()
        app = create_app(self.db_path)
        client = app.test_client()
        self._coach_login_custom(client, club_slug="fmc", email=coach_email, password=coach_password)

        response = client.get("/club/fmc/roster")
        self.assertEqual(response.status_code, 200)
        soup = BeautifulSoup(response.data, "html.parser")
        select_all = soup.select_one('input[aria-label="Select all filtered swimmers"]')
        self.assertIsNotNone(select_all)
        self.assertNotIn("disabled", select_all.attrs)
        self.assertIsNotNone(soup.select_one(".roster-table-actions button.button-danger"))

    def test_roster_can_show_previous_course_seasons_and_keeps_over_18_swimmers(self) -> None:
        app = create_app(self.db_path)
        client = app.test_client()
        self._coach_login(client)
        connection = connect_test_db(self.db_path)
        connection.execute(
            """
            INSERT INTO swimmers (
                swimmer_id, name, gender, hometown, swimmer_age, roster_page,
                roster_url, swimmer_url, last_seen_at, last_synced_at, last_error,
                usaswimming_id
            ) VALUES (999, 'Aged Out Swimmer', 'M', NULL, 19, 0, '', '',
                      '2026-08-10', NULL, NULL, 'AGEDOUT1234567')
            """
        )
        connection.execute(
            """
            INSERT INTO swimmer_identity_profiles (
                swimmer_id, first_name, last_name, preferred_name, birth_date, updated_at
            ) VALUES (999, 'Aged Out', 'Swimmer', '', '2007-01-01', '2026-08-10')
            """
        )
        connection.execute(
            """
            INSERT OR IGNORE INTO team_rosters (
                name, roster_kind, season_id, course_type, owner_only,
                created_at, created_by, updated_at, updated_by
            ) VALUES ('2025-2026 Short Course', 'seasonal', 29, 'short', 0,
                      '2026-08-10', 'test', '2026-08-10', 'test')
            """
        )
        historical_roster_id = connection.execute(
            """
            SELECT team_roster_id FROM team_rosters
            WHERE season_id = 29 AND course_type = 'short'
            """
        ).fetchone()[0]
        connection.executemany(
            """
            INSERT OR IGNORE INTO team_roster_members (
                team_roster_id, swimmer_id, eligibility_age,
                added_at, added_by, updated_at, updated_by
            ) VALUES (?, ?, ?, '2026-08-10', 'test', '2026-08-10', 'test')
            """,
            [(historical_roster_id, 1, 15), (historical_roster_id, 999, 19)],
        )
        connection.execute(
            """
            INSERT INTO swimmers (
                swimmer_id, name, gender, hometown, swimmer_age, roster_page,
                roster_url, swimmer_url, last_seen_at, last_synced_at, last_error,
                usaswimming_id
            ) VALUES (998, 'Incomplete Swimmer', 'F', NULL, 15, 0, '', '',
                      '2026-08-10', NULL, NULL, NULL)
            """
        )
        connection.execute(
            """
            INSERT INTO swimmers (
                swimmer_id, name, gender, hometown, swimmer_age, roster_page,
                roster_url, swimmer_url, last_seen_at, last_synced_at, last_error,
                usaswimming_id
            ) VALUES (997, 'Unknown Age Swimmer', 'F', NULL, NULL, 0, '', '',
                      '2026-08-10', NULL, NULL, 'UNKNOWN1234567')
            """
        )
        current_defaults = current_season_defaults()
        connection.execute(
            """
            INSERT INTO team_rosters (
                name, roster_kind, season_id, course_type, owner_only,
                created_at, created_by, updated_at, updated_by
            ) VALUES (?, 'seasonal', ?, ?, 0, '2026-08-10', 'test', '2026-08-10', 'test')
            """,
            (
                current_defaults["season_label"],
                current_defaults["season_id"],
                current_defaults["course_type"],
            ),
        )
        current_roster_id = connection.execute(
            """
            SELECT team_roster_id FROM team_rosters
            WHERE season_id = ? AND course_type = ?
            """,
            (current_defaults["season_id"], current_defaults["course_type"]),
        ).fetchone()[0]
        connection.executemany(
            """
            INSERT INTO team_roster_members (
                team_roster_id, swimmer_id, eligibility_age,
                added_at, added_by, updated_at, updated_by
            ) VALUES (?, ?, ?, '2026-08-10', 'test', '2026-08-10', 'test')
            """,
            [(current_roster_id, 1, 15), (current_roster_id, 998, 15), (current_roster_id, 997, None)],
        )
        connection.commit()
        connection.close()

        current_response = client.get("/club/fmc/roster")
        self.assertEqual(current_response.status_code, 200)
        self.assertNotIn(b"Aged Out Swimmer", current_response.data)
        self.assertIn(b"Unknown Age Swimmer", current_response.data)
        self.assertIn(b"2025-2026 Short Course", current_response.data)
        current_soup = BeautifulSoup(current_response.data, "html.parser")
        season_selector = current_soup.select_one('select[name="roster_key"]')
        self.assertEqual(season_selector.get("@change"), "rememberRosterSeason($event)")
        self.assertIsNone(season_selector.find_next_sibling("button"))
        current_payload = json.loads(current_soup.select_one("#roster-page-data").string)
        incomplete = next(row for row in current_payload["swimmers"] if row["swimmer_id"] == 998)
        self.assertEqual(incomplete["identity_status"], "Needs identity review")
        self.assertEqual(
            [row["identity_status"] == "Complete" for row in current_payload["swimmers"]],
            sorted(row["identity_status"] == "Complete" for row in current_payload["swimmers"]),
        )

        historical_response = client.get("/club/fmc/roster?roster_key=29:short")
        self.assertEqual(historical_response.status_code, 200)
        historical_soup = BeautifulSoup(historical_response.data, "html.parser")
        self.assertIn(b"2025-2026 Short Course", historical_response.data)
        self.assertIn(b"Aged Out Swimmer", historical_response.data)
        historical_payload = json.loads(historical_soup.select_one("#roster-page-data").string)
        over_18 = next(row for row in historical_payload["swimmers"] if row["swimmer_id"] == 999)
        self.assertEqual(over_18["age_group"], ">18")
        self.assertIsNone(historical_soup.select_one('[data-dialog-open="add-swimmer-dialog"]'))
        self.assertEqual([row["swimmer_id"] for row in historical_payload["swimmers"]], [1, 999])
        self.assertEqual(historical_payload["swimmers"][0]["swimmer_age"], 15)
        self.assertEqual(historical_payload["swimmers"][0]["age_group"], "15-16")
        self.assertEqual(historical_payload["swimmers"][0]["current_groups"], ["15-16"])

        historical_results = response_data(client.get("/club/fmc/api/v1/athletes?roster_key=29:short"))["swimmers"]
        self.assertEqual([row["swimmer_id"] for row in historical_results], [1, 999])
        self.assertEqual(historical_results[0]["swimmer_age"], 15)
        self.assertEqual(
            client.get("/club/fmc/api/v1/athletes/999?roster_key=29:short&season_key=29:short").status_code,
            200,
        )

    def test_current_season_setup_requires_csrf_and_locks_season_id(self) -> None:
        manager_email = "season-manager@fmcaquatic.com"
        manager_password = "SeasonManager123!"
        insert_coach_account(
            self.db_path,
            email=manager_email,
            password_hash=generate_password_hash(manager_password),
            club_slug="fmc",
            is_active=1,
            role="admin",
        )
        self._configure_roster(season_id=29, course_type="short", swimmer_ids=(1,))
        app = create_app(self.db_path)
        client = app.test_client()
        self._coach_login_custom(client, club_slug="fmc", email=manager_email, password=manager_password)
        season_id = current_season_id()

        self.assertEqual(
            client.post(
                "/club/fmc/current-season/setup",
                data={"mode": "upload", "season_id": str(season_id), "course_type": "short"},
            ).status_code,
            400,
        )
        csrf_token = self._csrf_token(client, "/club/fmc/current-season/setup")
        preview_response = client.get(
            "/club/fmc/current-season/setup?season_id=31&source_roster_key=29:short&course_type=long"
        )
        preview_soup = BeautifulSoup(preview_response.data, "html.parser")
        self.assertEqual(preview_soup.select_one(".season-settings-card").name, "section")
        self.assertEqual(len(preview_soup.select(".season-choice-radio")), 2)
        self.assertIsNotNone(preview_soup.select_one("dialog.season-roster-dialog .season-review-list"))
        self.assertIsNone(preview_soup.select_one(".season-roster-card > .season-review-list"))
        self.assertEqual(
            [button.get_text(" ", strip=True) for button in preview_soup.select("dialog .season-save-actions button")],
            ["Save and continue"],
        )
        self.assertEqual(
            preview_soup.select_one('input[name="season_id"]').get(":value"),
            "seasonId",
        )
        self.assertIsNotNone(
            preview_soup.select_one('select[x-model="seasonId"] option[value="31"][selected]')
        )
        self.assertIsNotNone(
            preview_soup.select_one('select[x-model="courseType"] option[value="long"][selected]')
        )
        self.assertIn(
            "2025-2026 Short Course",
            [option.get_text(" ", strip=True) for option in preview_soup.select('select[name="source_roster_key"] option')],
        )
        csv_body = "\n".join(
            [
                "First Name,Last Name,DOB,Gender,USA Swimming ID",
                "Setup,Swimmer,2013-01-01,F,SETUP12345678",
            ]
        )
        save_response = client.post(
            "/club/fmc/current-season/setup",
            data={
                "csrf_token": csrf_token,
                "mode": "upload",
                "season_id": str(season_id),
                "course_type": "short",
                "roster_file": (io.BytesIO(csv_body.encode("utf-8")), "season.csv"),
            },
            content_type="multipart/form-data",
            follow_redirects=False,
        )
        self.assertEqual(save_response.status_code, 200)
        review = BeautifulSoup(save_response.data, "html.parser")
        self.assertIn("Nothing has been saved yet", review.get_text())
        fields = {node["name"]: node.get("value", "") for node in review.select('input[type="hidden"]')}
        save_response = client.post("/club/fmc/current-season/setup", data=fields)
        self.assertEqual(save_response.status_code, 302)

        connection = connect_test_db(self.db_path)
        roster = connection.execute(
            "SELECT course_type FROM team_rosters WHERE roster_kind = 'seasonal' AND season_id = ? AND course_type = 'short'",
            (season_id,),
        ).fetchone()
        setup_swimmer = connection.execute(
            "SELECT swimmer_id FROM swimmers WHERE usaswimming_id = 'SETUP12345678'"
        ).fetchone()
        connection.close()
        self.assertEqual(roster, ("short",))
        self.assertIsNotNone(setup_swimmer)
        configured_home = client.get("/club/fmc/")
        self.assertNotIn(b"Edit current season", configured_home.data)

        edit_page = client.get("/club/fmc/current-season/edit")
        edit_soup = BeautifulSoup(edit_page.data, "html.parser")
        self.assertEqual(edit_soup.select_one(".season-settings-card").name, "section")
        self.assertIsNotNone(edit_soup.select_one(".season-edit-roster-card"))
        self.assertIsNotNone(edit_soup.select_one("dialog.season-roster-dialog .season-review-list"))
        self.assertIsNone(edit_soup.select_one(".season-edit-roster-card .season-review-list"))
        self.assertEqual(len(edit_soup.select(".season-roster-filters label")), 3)
        self.assertIsNotNone(edit_soup.select_one('#season-correction-dialog input[name="roster_file"]'))
        self.assertEqual(
            edit_soup.select_one('#season-correction-dialog input[name="mode"]')["value"],
            "correction",
        )

        locked_response = client.post(
            "/club/fmc/current-season/setup",
            data={
                "csrf_token": csrf_token,
                "mode": "upload",
                "season_id": str(season_id),
                "course_type": "short",
                "roster_file": (io.BytesIO(csv_body.encode("utf-8")), "season.csv"),
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(locked_response.status_code, 400)
        self.assertIn(b"immutable", locked_response.data)

        correction_response = client.post(
            "/club/fmc/current-season/edit",
            data={
                "csrf_token": csrf_token,
                "mode": "correction",
                "season_id": str(season_id),
                "course_type": "short",
                "roster_file": (io.BytesIO(csv_body.encode("utf-8")), "correction.csv"),
            },
            content_type="multipart/form-data",
            follow_redirects=False,
        )
        self.assertEqual(correction_response.status_code, 200)
        review = BeautifulSoup(correction_response.data, "html.parser")
        self.assertIn("Nothing has been saved yet", review.get_text())
        fields = {node["name"]: node.get("value", "") for node in review.select('input[type="hidden"]')}
        correction_response = client.post("/club/fmc/current-season/edit", data=fields)
        self.assertEqual(correction_response.status_code, 302)

        edit_response = client.post(
            "/club/fmc/current-season/edit",
            data={
                "csrf_token": csrf_token,
                "mode": "edit",
                "season_id": str(season_id),
                "course_type": "short",
                "retained_swimmer_id": str(setup_swimmer[0]),
            },
            follow_redirects=False,
        )
        self.assertEqual(edit_response.status_code, 302)
        connection = connect_test_db(self.db_path)
        self.assertEqual(
            connection.execute(
                "SELECT course_type FROM team_rosters WHERE roster_kind = 'seasonal' AND season_id = ? AND course_type = 'short'",
                (season_id,),
            ).fetchone()[0],
            "short",
        )
        connection.close()

    def test_archive_is_owner_only_and_restores_preserved_history(self) -> None:
        owner_email = "club-owner@fmcaquatic.com"
        owner_password = "ClubOwner123!"
        insert_coach_account(
            self.db_path,
            email=owner_email,
            password_hash=generate_password_hash(owner_password),
            club_slug="fmc",
            is_active=1,
            role="owner",
        )
        self._configure_roster(swimmer_ids=(1,))
        app = create_app(self.db_path)
        client = app.test_client()
        self._coach_login(client)
        csrf_token = self._csrf_token(client, "/club/fmc/roster")

        connection = connect_test_db(self.db_path)
        connection.row_factory = sqlite3.Row
        install_club_namespace(connection, "fmc", include_results_tables=True, include_hy3_tables=True)
        self.assertTrue(archive_swimmer(connection, 1, actor="owner@example.com"))
        connection.close()
        self.assertEqual(client.get("/club/fmc/current-season/archive").status_code, 403)
        self.assertEqual(
            client.post(
                "/club/fmc/current-season/archive/1/restore",
                data={"csrf_token": csrf_token},
            ).status_code,
            403,
        )

        client.get("/club/fmc/logout")
        self._coach_login_custom(client, club_slug="fmc", email=owner_email, password=owner_password)
        archive_page = client.get("/club/fmc/current-season/archive")
        self.assertEqual(archive_page.status_code, 200)
        self.assertIn(b"Alice Example", archive_page.data)
        history_page = client.get("/club/fmc/current-season/archive/1")
        self.assertEqual(history_page.status_code, 200)
        self.assertIn(b"Spring Invite", history_page.data)
        self.assertIn(b"100 Y Free", history_page.data)

        owner_csrf = self._csrf_token(client, "/club/fmc/current-season/archive")
        restore_response = client.post(
            "/club/fmc/current-season/archive/1/restore",
            data={"csrf_token": owner_csrf},
            follow_redirects=True,
        )
        self.assertEqual(restore_response.status_code, 200)
        self.assertEqual(client.get("/club/fmc/api/v1/athletes/1").status_code, 200)

    def test_planned_meet_details_and_entry_paths(self) -> None:
        manager_email = "meet-manager@fmcaquatic.com"
        manager_password = "MeetManager123!"
        insert_coach_account(
            self.db_path,
            email=manager_email,
            password_hash=generate_password_hash(manager_password),
            club_slug="fmc",
            is_active=1,
            role="admin",
        )
        app = create_app(self.db_path)
        client = app.test_client()
        self._coach_login_custom(client, club_slug="fmc", email=manager_email, password=manager_password)
        csrf_token = self._csrf_token(client, "/club/fmc/meets")
        create_response = save_meet_form(client,
            data={
                "csrf_token": csrf_token,
                "name": "Fall Kickoff",
                "start_date": "2026-09-12",
                "end_date": "2026-09-13",
                "course": "Y",
                "status": "draft",
            },
            follow_redirects=False,
        )
        self.assertEqual(create_response.status_code, 201)
        detail_path = create_response.headers["Location"]
        planned_meet_id = int(detail_path.rsplit("/", 1)[-1])
        meets_response = client.get("/club/fmc/meets")
        meets_soup = BeautifulSoup(meets_response.data, "html.parser")
        self.assertEqual(meets_response.status_code, 200)
        self.assertIsNotNone(meets_soup.select_one(".meet-list-sidebar"))
        self.assertIsNotNone(meets_soup.select_one(".meet-table-panel"))
        self.assertEqual(
            [header.get_text(" ", strip=True) for header in meets_soup.select(".meet-table thead th")],
            ["Date", "Meet", "Location", "Course", "Status", "Actions"],
        )
        self.assertIsNotNone(meets_soup.select_one('#meet-season-filter option[value="30:short"]'))
        self.assertEqual(
            meets_soup.select_one('#meet-season-filter option[value="30:short"]').get_text(strip=True),
            "2026-2027 Short Course",
        )
        self.assertIsNone(meets_soup.select_one('#meet-season-filter option[value="30:long"]'))
        self.assertEqual(
            [option.get("value") for option in meets_soup.select("#meet-season-filter option")[:2]],
            ["30:short", ""],
        )
        self.assertIsNone(meets_soup.select_one("#meet-course-filter"))
        self.assertIsNone(meets_soup.select_one(".meet-table-footer"))
        self.assertEqual(len(meets_soup.select(".meet-table .table-sort-button")), 5)
        self.assertNotIn("View, manage, and upload meet results.", meets_response.get_data(as_text=True))
        self.assertNotIn("Choose the workflow that matches", meets_response.get_data(as_text=True))
        self.assertIn("Enter the dates, course, and location before results are available.", meets_response.get_data(as_text=True))
        self.assertIn("Upload a Hy-Tek file to create the meet and add its results.", meets_response.get_data(as_text=True))
        self.assertIsNotNone(meets_soup.select_one('a[href="/club/fmc/upload/?create_meet=1"]'))
        self.assertIsNotNone(meets_soup.select_one(f'tr[data-meet-row="{planned_meet_id}"]'))
        self.assertIn(b"Future meet", meets_response.data)
        public_id = create_response.json["data"]["public_id"]
        self.assertRegex(public_id, r"^[a-f0-9]{32}$")
        detail_response = client.get(f"/club/fmc/meets/{public_id}")
        detail_soup = BeautifulSoup(detail_response.data, "html.parser")
        self.assertIn(b"Meet information", detail_response.data)
        self.assertIn(b"Add results", detail_response.data)
        self.assertIn(b"Mark entries", detail_response.data)
        self.assertIsNotNone(detail_soup.select_one(".meet-detail-overview"))
        self.assertEqual(len(detail_soup.select(".meet-detail-stat-grid article")), 4)
        self.assertIsNotNone(detail_soup.select_one("a.button-secondary.meet-entry-action"))
        self.assertIsNotNone(detail_soup.select_one('button[data-dialog-open="edit-meet-dialog"]'))
        information = detail_soup.select_one(".meet-detail-information")
        self.assertIsNotNone(information)
        self.assertIsNotNone(detail_soup.select_one('a.meet-back-link[href="/club/fmc/meets"]'))
        self.assertNotIn(b"Attendance", detail_response.data)
        self.assertIsNotNone(
            detail_soup.select_one(f'a[href="/club/fmc/spreadsheet?planned_meet_id={planned_meet_id}"]')
        )
        entry_page = client.get(f"/club/fmc/spreadsheet?planned_meet_id={planned_meet_id}")
        entry_soup = BeautifulSoup(entry_page.data, "html.parser")
        self.assertEqual(
            entry_soup.select_one(".sheet-root")["data-entry-return-url"],
            f"/club/fmc/meets/{public_id}",
        )
        self.assertIn(b"Find swimmer", entry_page.data)
        self.assertIn(b"Entered swimmers only", entry_page.data)
        self.assertIsNotNone(
            detail_soup.select_one(f'a[href="/club/fmc/upload/?planned_meet_id={planned_meet_id}"]')
        )
        contextual_upload = client.get(f"/club/fmc/upload/?planned_meet_id={planned_meet_id}")
        self.assertIn(b"Add results to Fall Kickoff", contextual_upload.data)
        contextual_upload_soup = BeautifulSoup(contextual_upload.data, "html.parser")
        self.assertIsNotNone(contextual_upload_soup.select_one(f'input[name="planned_meet_id"][value="{planned_meet_id}"]'))
        self.assertIsNotNone(contextual_upload_soup.select_one(".import-dropzone-icon svg"))
        self.assertIsNotNone(contextual_upload_soup.select_one(".visually-hidden-file"))
        self.assertIsNotNone(contextual_upload_soup.select_one(".import-upload-progress"))
        self.assertIsNotNone(contextual_upload_soup.select_one('a.page-back-button[href="/club/fmc/meets/%s"]' % public_id))
        preview_response = upload_review(client,
            data={
                "csrf_token": csrf_token,
                "planned_meet_id": str(planned_meet_id),
                "hy3_files": (
                    io.BytesIO(build_hy3_fixture(last_name="Example", first_name="Alice").encode("latin-1")),
                    "fall-kickoff.hy3",
                ),
            },
            content_type="multipart/form-data",
        )
        preview_soup = BeautifulSoup(preview_response.data, "html.parser")
        self.assertIn(b"These results will be added to", preview_response.data)
        self.assertNotIn(b"Which meet is this?", preview_response.data)
        self.assertIsNotNone(
            preview_soup.select_one(f'input[name="planned_meet_id_0"][value="{planned_meet_id}"]')
        )

    def test_multi_file_review_keeps_each_meet_target_independent(self) -> None:
        app = create_app(self.db_path)
        client = app.test_client()
        self._coach_login(client)
        csrf_token = self._csrf_token(client, "/club/fmc/meets")

        planned_meet_ids: list[int] = []
        for name, start_date in (("Winter Invite", "2026-02-14"), ("Spring Invite", "2026-03-21")):
            response = save_meet_form(client,
                data={
                    "csrf_token": csrf_token,
                    "name": name,
                    "start_date": start_date,
                    "course": "Y",
                    "status": "open",
                },
                follow_redirects=False,
            )
            planned_meet_ids.append(int(response.headers["Location"].rsplit("/", 1)[-1]))

        files = []
        for index, (name, hy3_date) in enumerate(
            (("Winter Invite", "02142026"), ("Spring Invite", "03212026")),
            start=1,
        ):
            contents = "\n".join(
                [
                    build_b1_line(name=name, start_date=hy3_date, end_date=hy3_date),
                    *build_result_swimmer_lines(
                        team_code="FMC",
                        member_number=f"1000{index}",
                        last_name="Example",
                        first_name="Alice",
                        usaswimming_id="ABCDEF12345678",
                        time_seconds=60.0 - index,
                    ),
                ]
            ).encode("latin-1")
            files.append((io.BytesIO(contents), f"meet-{index}.hy3"))

        preview_response = upload_review(client,
            data={
                "csrf_token": csrf_token,
                "planned_meet_id": str(planned_meet_ids[0]),
                "hy3_files": files,
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(preview_response.status_code, 200)
        soup = BeautifulSoup(preview_response.data, "html.parser")
        self.assertEqual(soup.select_one(".import-hero h1").get_text(strip=True), "Review meet results")
        self.assertEqual(soup.select_one(".import-page")["data-review-count"], "2")
        self.assertEqual(soup.select_one(".import-page")["data-max-upload-files"], "100")
        self.assertEqual(soup.select_one(".import-page")["data-max-upload-bytes"], str(100 * 1024 * 1024))
        self.assertEqual(len(soup.select(".import-preview")), 2)
        self.assertIsNone(soup.select_one(".import-history"))
        self.assertIsNone(soup.select_one('input[name="planned_meet_id_0"]'))
        self.assertIsNone(soup.select_one('input[name="planned_meet_id_1"]'))
        selected_meet_ids = [
            int(select.select_one("option[selected]")["value"])
            for select in soup.select('select[name^="planned_meet_id_"]')
        ]
        self.assertEqual(selected_meet_ids, planned_meet_ids)
        for select in soup.select('select[name^="planned_meet_id_"]'):
            self.assertEqual(
                [option["value"] for option in select.select("option")],
                [*map(str, planned_meet_ids[::-1]), "new", ""],
            )
        group_page = BeautifulSoup(client.get("/club/fmc/team-results/group-sheet").data, "html.parser")
        self.assertIsNone(group_page.select_one(".meet-picker-dialog"))
        self.assertIsNone(json.loads(group_page.select_one("[data-entry-context]").string))
        meets_page = BeautifulSoup(client.get("/club/fmc/meets").data, "html.parser")
        self.assertEqual(
            [int(row["data-meet-row"]) for row in meets_page.select("[data-meet-row]")],
            planned_meet_ids,
        )
        self.assertIsNone(soup.select_one('.import-review-navigation'))
        self.assertTrue(all('x-show' in panel.attrs for panel in soup.select('.import-preview')))
        self.assertEqual(soup.select_one('.import-review-submit-actions button[type="submit"]').get_text(strip=True), 'Add only this meet')
        self.assertEqual(
            soup.select_one('.import-confirm-actions button[type="submit"]').get_text(strip=True),
            "Add only this meet",
        )
        self.assertEqual(
            soup.select_one(".import-confirm-actions").get("aria-live"),
            "polite",
        )
        self.assertEqual(
            soup.select_one("a.page-back-button")["data-confirm-leave"],
            "Leave this review? Your work is unsaved.",
        )
        self.assertEqual(
            soup.select_one(".import-review-submit-actions a")["data-confirm-leave"],
            "Leave this review? Your work is unsaved.",
        )

        filenames = [node["value"] for node in soup.select('input[name="filenames"]')]
        confirm_response = confirm_review(client,
            data={
                "csrf_token": csrf_token,
                "filenames": filenames,
                "mode_0": "club",
                "mode_1": "club",
                "planned_meet_id_0": str(planned_meet_ids[0]),
                "planned_meet_id_1": str(planned_meet_ids[1]),
            },
            follow_redirects=False,
        )
        self.assertEqual(confirm_response.status_code, 302)
        connection = connect_test_db(self.db_path)
        links = connection.execute(
            """
            SELECT planned_meet_id, COUNT(*)
            FROM planned_meet_result_links
            WHERE planned_meet_id IN (?, ?)
            GROUP BY planned_meet_id
            ORDER BY planned_meet_id
            """,
            planned_meet_ids,
        ).fetchall()
        connection.close()
        self.assertEqual([(row[0], row[1]) for row in links], [(planned_meet_ids[0], 1), (planned_meet_ids[1], 1)])

    def test_planned_meet_entries_are_editable_until_results_and_export_current_state(self) -> None:
        manager_email = "entry-manager@fmcaquatic.com"
        manager_password = "EntryManager123!"
        insert_coach_account(
            self.db_path,
            email=manager_email,
            password_hash=generate_password_hash(manager_password),
            club_slug="fmc",
            is_active=1,
            role="admin",
        )
        self._configure_roster(swimmer_ids=(1,))
        app = create_app(self.db_path)
        client = app.test_client()
        self._coach_login_custom(client, club_slug="fmc", email=manager_email, password=manager_password)
        csrf_token = self._csrf_token(client, "/club/fmc/meets")
        client.post(
            "/club/fmc/roster/swimmers",
            data={
                "csrf_token": csrf_token,
                "first_name": "Noah",
                "last_name": "NotAttending",
                "gender": "M",
                "birth_date": "2014-01-01",
                "usaswimming_id": "NOAH12345678",
            },
        )
        create_response = save_meet_form(client,
            data={
                "csrf_token": csrf_token,
                "name": "Entry Test Meet",
                "start_date": "2026-09-12",
                "course": "Y",
                "status": "draft",
            },
            follow_redirects=False,
        )
        planned_meet_id = int(create_response.headers["Location"].rsplit("/", 1)[-1])

        sheet_response = client.get(f"/club/fmc/api/v1/meets/{planned_meet_id}/entry-sheet")
        self.assertEqual(sheet_response.status_code, 200)
        initial_sheet = response_data(sheet_response)
        self.assertTrue(initial_sheet["can_edit"])
        self.assertEqual(len(initial_sheet["events"]), 18)
        self.assertTrue(all("attendance_status" not in row for row in initial_sheet["swimmers"]))
        event_key = initial_sheet["events"][0]["event_key"]
        entry_response = client.post(
            f"/club/fmc/api/v1/meets/{planned_meet_id}/entries",
            json={"entries": [{"swimmer_id": 1, "event_key": event_key}]},
            headers={"Idempotency-Key": __import__("uuid").uuid4().hex, "X-CSRF-Token": csrf_token},
        )
        self.assertEqual(entry_response.status_code, 200)
        self.assertEqual(response_data(entry_response)["saved"], 1)

        group_sheet = response_data(client.get(
            "/club/fmc/api/v1/reports/group-times?season_id=30&gender=F&age_group=15-16&course=Y"
        ))
        alice_sheet = next(row for row in group_sheet["athletes"] if row["name"] == "Alice Example")
        planned_row = next(
            row for row in alice_sheet["meets"] if row.get("planned_meet_id") == planned_meet_id
        )
        self.assertTrue(planned_row["participated"])
        self.assertEqual(planned_row["cells"][event_key]["entry_status"], "entered")

        csv_response = client.post(
            f"/club/fmc/spreadsheet/export/meet/{planned_meet_id}/csv",
            data={"csrf_token": csrf_token},
        )
        self.assertEqual(csv_response.status_code, 200)
        csv_text = csv_response.data.decode("utf-8-sig")
        self.assertIn("Alice Example,15-16,X", csv_text)
        self.assertIn("Noah NotAttending,12,", csv_text)
        xlsx_response = client.post(
            f"/club/fmc/spreadsheet/export/meet/{planned_meet_id}/xlsx",
            data={"csrf_token": csrf_token},
        )
        self.assertEqual(xlsx_response.status_code, 200)
        workbook = load_workbook(io.BytesIO(xlsx_response.data))
        worksheet = workbook["Meet Entries"]
        alice_row = next(row for row in worksheet.iter_rows() if row[0].value == "Alice Example")
        noah_row = next(row for row in worksheet.iter_rows() if row[0].value == "Noah NotAttending")
        self.assertEqual(alice_row[2].value, "X")
        self.assertEqual(noah_row[2].fill.fgColor.rgb, "00D9D9D9")
        connection = connect_test_db(self.db_path)
        entry_count = connection.execute(
            "SELECT COUNT(*) FROM planned_meet_entries WHERE planned_meet_id = ?",
            (planned_meet_id,),
        ).fetchone()[0]
        connection.close()
        self.assertEqual(entry_count, 1)

        connection = connect_test_db(self.db_path)
        try:
            linked_result = connection.execute(
                """
                SELECT meet_id, source_url, event_distance, event_stroke
                FROM results
                WHERE swimmer_id = 1 AND event_stroke IN ('1', '2', '3', '4', '5')
                ORDER BY meet_id
                LIMIT 1
                """
            ).fetchone()
            connection.execute(
                """
                INSERT INTO planned_meet_result_links (
                    planned_meet_id, imported_meet_id, source_file, linked_at, linked_by
                ) VALUES (?, ?, ?, '2026-09-14T12:00:00+00:00', 'entry-manager@fmcaquatic.com')
                """,
                (planned_meet_id, linked_result[0], linked_result[1]),
            )
            connection.commit()
        finally:
            connection.close()

        linked_sheet = response_data(client.get(f"/club/fmc/api/v1/meets/{planned_meet_id}/entry-sheet"))
        self.assertFalse(linked_sheet["can_edit"])
        self.assertNotIn({"swimmer_id": 1, "event_key": event_key}, linked_sheet["entries"])
        rejected = client.post(
            f"/club/fmc/api/v1/meets/{planned_meet_id}/entries",
            json={"entries": [{"swimmer_id": 1, "event_key": event_key}]},
            headers={"Idempotency-Key": __import__("uuid").uuid4().hex, "X-CSRF-Token": csrf_token},
        )
        self.assertEqual(rejected.status_code, 403)
        self.assertIn("read-only", rejected.get_data(as_text=True))
        self.assertIn(
            {
                "swimmer_id": 1,
                "event_key": f"{linked_result[2]} { {'1': 'FR', '2': 'BK', '3': 'BR', '4': 'FL', '5': 'IM'}[linked_result[3]] }",
            },
            linked_sheet["entries"],
        )
        updated_detail = client.get(f"/club/fmc/meets/{planned_meet_id}", follow_redirects=True)
        self.assertIn(b"Update results", updated_detail.data)
        self.assertNotIn(b">Add results</span>", updated_detail.data)
        self.assertIn(
            b"Update results for Entry Test Meet",
            client.get(f"/club/fmc/upload/?planned_meet_id={planned_meet_id}").data,
        )

    def test_full_event_catalog_filters_hidden_entries_blank_courses_and_csv_attendance(self) -> None:
        manager_email = "entry-scope@fmcaquatic.com"
        manager_password = "EntryScope123!"
        insert_coach_account(
            self.db_path,
            email=manager_email,
            password_hash=generate_password_hash(manager_password),
            club_slug="fmc",
            is_active=1,
            role="admin",
        )
        scoped_email = "entry-visible@fmcaquatic.com"
        scoped_password = "EntryVisible123!"
        insert_coach_account(
            self.db_path,
            email=scoped_email,
            password_hash=generate_password_hash(scoped_password),
            club_slug="fmc",
            is_active=1,
            role="coach",
            scope_can_manage_meets=1,
            scope_gender="F",
            scope_age_group="15-16",
        )
        self._configure_roster(swimmer_ids=(1,))
        app = create_app(self.db_path)
        client = app.test_client()
        self._coach_login_custom(client, club_slug="fmc", email=manager_email, password=manager_password)
        csrf_token = self._csrf_token(client, "/club/fmc/meets")
        client.post(
            "/club/fmc/roster/swimmers",
            data={
                "csrf_token": csrf_token,
                "first_name": "Noah",
                "last_name": "Hidden",
                "gender": "M",
                "birth_date": "2014-01-01",
                "usaswimming_id": "NOAH12345679",
            },
        )
        create_response = save_meet_form(client,
            data={
                "csrf_token": csrf_token,
                "name": "Filtered Entry Meet",
                "start_date": "2026-09-08",
                "course": "Y",
                "status": "draft",
            },
            follow_redirects=False,
        )
        planned_meet_id = int(create_response.headers["Location"].rsplit("/", 1)[-1])
        full_sheet = response_data(client.get(f"/club/fmc/api/v1/meets/{planned_meet_id}/entry-sheet"))
        lcm_response = save_meet_form(client,
            data={
                "csrf_token": csrf_token,
                "name": "Full LCM Catalog Meet",
                "start_date": "2027-06-08",
                "course": "L",
                "status": "draft",
            },
            follow_redirects=False,
        )
        lcm_meet_id = int(lcm_response.headers["Location"].rsplit("/", 1)[-1])
        lcm_sheet = response_data(client.get(f"/club/fmc/api/v1/meets/{lcm_meet_id}/entry-sheet"))
        self.assertEqual(len(lcm_sheet["events"]), 17)
        selected_keys = [full_sheet["events"][2]["event_key"], full_sheet["events"][0]["event_key"]]
        event_response = client.post(
            f"/club/fmc/api/v1/meets/{planned_meet_id}/events",
            json={"event_keys": selected_keys},
            headers={"Idempotency-Key": __import__("uuid").uuid4().hex, "X-CSRF-Token": csrf_token},
        )
        self.assertEqual(event_response.status_code, 404)
        filtered_sheet = response_data(client.get(
            f"/club/fmc/api/v1/meets/{planned_meet_id}/entry-sheet?gender=F&age_group=15-16"
        ))
        self.assertEqual(filtered_sheet["events"], full_sheet["events"])
        self.assertEqual([swimmer["name"] for swimmer in filtered_sheet["swimmers"]], ["Alice Example"])
        alice_id = filtered_sheet["swimmers"][0]["swimmer_id"]
        noah_id = next(swimmer["swimmer_id"] for swimmer in full_sheet["swimmers"] if swimmer["name"] == "Noah Hidden")
        save_all = client.post(
            f"/club/fmc/api/v1/meets/{planned_meet_id}/entries",
            json={
                "entries": [
                    {"swimmer_id": alice_id, "event_key": selected_keys[0]},
                    {"swimmer_id": noah_id, "event_key": selected_keys[0]},
                ]
            },
            headers={"Idempotency-Key": __import__("uuid").uuid4().hex, "X-CSRF-Token": csrf_token},
        )
        self.assertEqual(save_all.status_code, 200)
        save_visible = client.post(
            f"/club/fmc/api/v1/meets/{planned_meet_id}/entries",
            json={"entries": [], "gender": "F", "age_groups": ["15-16"]},
            headers={"Idempotency-Key": __import__("uuid").uuid4().hex, "X-CSRF-Token": csrf_token},
        )
        self.assertEqual(save_visible.status_code, 200)
        remaining_sheet = response_data(client.get(f"/club/fmc/api/v1/meets/{planned_meet_id}/entry-sheet"))
        self.assertEqual(remaining_sheet["entries"], [{"event_key": selected_keys[0], "swimmer_id": noah_id}])

        csv_response = client.post(
            "/club/fmc/spreadsheet/export/results/csv",
            data={
                "csrf_token": csrf_token,
                "season_id": "29",
                "gender": "F",
                "age_group": "15-16",
                "course": "Y",
            },
        )
        self.assertEqual(csv_response.status_code, 200)
        self.assertNotIn("Filtered Entry Meet", csv_response.data.decode("utf-8-sig"))
        filtered_group_sheet = response_data(client.get(
            "/club/fmc/api/v1/reports/group-times?season_id=29&gender=F&age_group=15-16&course=Y"
        ))
        self.assertTrue(
            all(
                meet.get("planned_meet_id") != planned_meet_id
                for athlete in filtered_group_sheet["athletes"]
                for meet in athlete["meets"]
            )
        )

        blank_response = save_meet_form(client,
            data={
                "csrf_token": csrf_token,
                "name": "Course Pending Meet",
                "start_date": "2026-08-09",
                "course": "",
                "status": "draft",
            },
            follow_redirects=False,
        )
        blank_meet_id = int(blank_response.headers["Location"].rsplit("/", 1)[-1])
        blank_sheet = response_data(client.get(f"/club/fmc/api/v1/meets/{blank_meet_id}/entry-sheet"))
        self.assertEqual(blank_sheet["course"], "")
        self.assertEqual(blank_sheet["events"], [])
        self.assertFalse(blank_sheet["can_edit"])
        self.assertIn("course", blank_sheet["edit_error"].lower())
        blank_save = client.post(
            f"/club/fmc/api/v1/meets/{blank_meet_id}/entries",
            json={"entries": []},
            headers={"Idempotency-Key": __import__("uuid").uuid4().hex, "X-CSRF-Token": csrf_token},
        )
        self.assertEqual(blank_save.status_code, 403)

        client.get("/club/fmc/logout")
        self._coach_login_custom(client, club_slug="fmc", email=scoped_email, password=scoped_password)
        scoped_sheet = response_data(client.get(f"/club/fmc/api/v1/meets/{planned_meet_id}/entry-sheet"))
        self.assertTrue(scoped_sheet["can_edit"])
        self.assertEqual([swimmer["name"] for swimmer in scoped_sheet["swimmers"]], ["Alice Example"])

    def test_hy3_created_meet_uses_single_canonical_course_and_leaves_mixed_course_blank(self) -> None:
        app = create_app(self.db_path)
        client = app.test_client()
        self._coach_login(client)
        csrf_token = self._csrf_token(client, "/club/fmc/upload/?create_meet=1")

        def upload_and_confirm(filename: str, lines: list[str]) -> None:
            preview = upload_review(client,
                data={
                    "csrf_token": csrf_token,
                    "create_meet": "1",
                    "hy3_files": (io.BytesIO("\n".join(lines).encode("latin-1")), filename),
                },
                content_type="multipart/form-data",
            )
            self.assertEqual(preview.status_code, 200)
            soup = BeautifulSoup(preview.data, "html.parser")
            saved_filename = soup.select_one('input[name="filenames"]')["value"]
            response = confirm_review(client,
                data={
                    "csrf_token": csrf_token,
                    "create_meet": "1",
                    "filenames": saved_filename,
                    "mode_0": "club",
                    "planned_meet_id_0": "new",
                },
                follow_redirects=False,
            )
            self.assertEqual(response.status_code, 302)

        single_lines = [build_b1_line(name="Legacy Meter Meet"), build_c1_line("FMC")]
        single_lines.extend(
            [
                build_d1_line(
                    source_member_number="20001",
                    last_name="Example",
                    first_name="Alice",
                    preferred_name="",
                    usaswimming_id="",
                ),
                build_e1_line(member_number="20001"),
                build_e2_line(course="M", time_seconds=64.0),
            ]
        )
        upload_and_confirm("single-course.hy3", single_lines)

        mixed_lines = [build_b1_line(name="Mixed Course Meet"), build_c1_line("FMC")]
        mixed_lines.extend(
            [
                build_d1_line(
                    source_member_number="20002",
                    last_name="Example",
                    first_name="Alice",
                    preferred_name="",
                    usaswimming_id="",
                ),
                build_e1_line(member_number="20002", distance=100),
                build_e2_line(course="Y", time_seconds=65.0),
                build_e1_line(member_number="20002", distance=200),
                build_e2_line(course="L", time_seconds=130.0),
            ]
        )
        upload_and_confirm("mixed-course.hy3", mixed_lines)

        empty_lines = [
            build_b1_line(name="Empty Result Meet"),
            build_c1_line("FMC"),
            build_d1_line(
                source_member_number="20003",
                last_name="Example",
                first_name="Alice",
                preferred_name="",
                usaswimming_id="",
            ),
        ]
        upload_and_confirm("empty-course.hy3", empty_lines)

        connection = connect_test_db(self.db_path)
        rows = connection.execute(
            """
            SELECT name, course
            FROM planned_meets
            WHERE name IN ('Empty Result Meet', 'Legacy Meter Meet', 'Mixed Course Meet')
            ORDER BY name
            """
        ).fetchall()
        result_courses = connection.execute(
            """
            SELECT DISTINCT m.meet_name, r.event_course
            FROM results r
            JOIN swimmer_meets m ON m.swimmer_id = r.swimmer_id AND m.meet_id = r.meet_id
            WHERE m.meet_name IN ('Legacy Meter Meet', 'Mixed Course Meet')
            ORDER BY m.meet_name, r.event_course
            """
        ).fetchall()
        connection.close()
        self.assertEqual(
            rows,
            [("Empty Result Meet", None), ("Legacy Meter Meet", "S"), ("Mixed Course Meet", None)],
        )
        self.assertEqual(
            result_courses,
            [("Legacy Meter Meet", "S"), ("Mixed Course Meet", "L"), ("Mixed Course Meet", "Y")],
        )

    def test_linked_import_submit_populates_past_meet_entries_without_duplicates(self) -> None:
        self._configure_roster(season_id=29, course_type="short", swimmer_ids=(1,))
        app = create_app(self.db_path)
        client = app.test_client()
        self._coach_login(client)
        csrf_token = self._csrf_token(client, "/club/fmc/meets")
        create_response = save_meet_form(client,
            data={
                "csrf_token": csrf_token,
                "name": "Historical Entry Meet",
                "start_date": "2026-02-14",
                "course": "Y",
                "status": "draft",
            },
            follow_redirects=False,
        )
        planned_meet_id = int(create_response.headers["Location"].rsplit("/", 1)[-1])
        lines = [
            build_b1_line(name="Historical Entry Meet", start_date="02142026", end_date="02142026"),
            build_c1_line("FMC"),
            build_d1_line(
                source_member_number="30001",
                last_name="Example",
                first_name="Alice",
                preferred_name="",
                usaswimming_id="",
            ),
            build_e1_line(member_number="30001", distance=100, stroke="A"),
            build_e2_line(course="Y", time_seconds=59.5),
        ]
        preview = upload_review(client,
            data={
                "csrf_token": csrf_token,
                "planned_meet_id": str(planned_meet_id),
                "hy3_files": (io.BytesIO("\n".join(lines).encode("latin-1")), "historical-entry.hy3"),
            },
            content_type="multipart/form-data",
        )
        saved_filename = BeautifulSoup(preview.data, "html.parser").select_one('input[name="filenames"]')["value"]
        confirm_data = {
            "csrf_token": csrf_token,
            "filenames": saved_filename,
            "mode_0": "club",
            "planned_meet_id_0": str(planned_meet_id),
        }
        for attempt in range(2):
            if attempt:
                reprocess_submission(client, saved_filename, csrf_token)
            response = confirm_review(client, data=confirm_data, follow_redirects=False)
            self.assertEqual(response.status_code, 302)

        sheet = response_data(client.get(f"/club/fmc/api/v1/meets/{planned_meet_id}/entry-sheet"))
        self.assertEqual(
            [entry for entry in sheet["entries"] if entry["swimmer_id"] == 1],
            [{"swimmer_id": 1, "event_key": "100 FR"}],
        )

    def test_multiteam_hy3_requires_unaffiliated_decisions_and_ignores_other_teams(self) -> None:
        connection = connect_test_db(self.db_path)
        connection.execute(
            "UPDATE swimmers SET last_error = NULL, usaswimming_id = 'BEN00012345678' WHERE swimmer_id = 2"
        )
        connection.commit()
        connection.close()
        app = create_app(self.db_path)
        client = app.test_client()
        self._coach_login(client)
        csrf_token = self._csrf_token(client, "/club/fmc/upload/")
        lines = [build_b1_line(name="Multi Team Invite")]
        lines.extend(
            build_result_swimmer_lines(
                team_code="FMC",
                member_number="10001",
                last_name="Example",
                first_name="Alice",
                time_seconds=58.0,
            )
        )
        lines.extend(
            build_result_swimmer_lines(
                team_code="UN-0",
                member_number="10002",
                last_name="Sample",
                first_name="Ben",
                time_seconds=59.0,
                gender="M",
                usaswimming_id="BEN00012345678",
            )
        )
        lines.extend(
            build_result_swimmer_lines(
                team_code="UN-0",
                member_number="10003",
                last_name="Kid",
                first_name="Create",
                time_seconds=60.0,
            )
        )
        lines.extend(
            build_result_swimmer_lines(
                team_code="UN-0",
                member_number="10004",
                last_name="Kid",
                first_name="Ignore",
                time_seconds=61.0,
            )
        )
        lines.extend(
            build_result_swimmer_lines(
                team_code="UN-0",
                member_number="10005",
                last_name="Kid",
                first_name="Unresolved",
                time_seconds=62.0,
            )
        )
        lines.extend(
            build_result_swimmer_lines(
                team_code="OTHR",
                member_number="10006",
                last_name="Competitor",
                first_name="Other",
                time_seconds=63.0,
            )
        )
        file_data = "\n".join(lines).encode("latin-1")

        preview_response = upload_review(client,
            data={"csrf_token": csrf_token, "hy3_files": (io.BytesIO(file_data), "multi-team.hy3")},
            content_type="multipart/form-data",
        )
        self.assertEqual(preview_response.status_code, 200)
        self.assertNotIn(b"Other Competitor", preview_response.data)
        self.assertIn(b"4</strong><span>UN-0 swimmers need a decision", preview_response.data)
        self.assertIn(b"1</strong><span>other-team swimmers ignored", preview_response.data)
        soup = BeautifulSoup(preview_response.data, "html.parser")
        filename = soup.select_one('input[name="filenames"]')["value"]
        decision_selects = {
            select["aria-label"].removeprefix("Decision for "): select
            for select in soup.select('select[name^="decision_0_"]')
        }
        self.assertEqual(
            set(decision_selects),
            {"Ben Sample", "Create Kid", "Ignore Kid", "Unresolved Kid", "Alice Example"},
        )
        ben_select = decision_selects["Ben Sample"]
        self.assertEqual(ben_select.select_one("option:checked")["value"], "")
        self.assertEqual(
            [option["value"] for option in ben_select.select("option") if option["value"].startswith("match:")],
            ["match:2"],
        )
        self.assertIsNone(ben_select.select_one('option[value="create"]'))

        confirm_data = {
            "csrf_token": csrf_token,
            "filenames": filename,
            "mode_0": "club",
            "planned_meet_id_0": "new",
            ben_select["name"]: "create",
            decision_selects["Create Kid"]["name"]: "create",
            decision_selects["Ignore Kid"]["name"]: "ignore",
        }
        first_import = confirm_review(client,
            data=confirm_data,
            follow_redirects=False,
        )
        self.assertEqual(first_import.status_code, 302)
        summary = client.get(first_import.headers["Location"])
        self.assertIn(b"3 results", summary.data)
        self.assertIn(b"3 connected to the roster", summary.data)
        self.assertIn(b"3 UN-0 decisions applied", summary.data)
        self.assertIn(b"1 UN-0 left unresolved", summary.data)
        self.assertIn(b"1 other-team swimmer ignored", summary.data)

        connection = connect_test_db(self.db_path)
        connection.row_factory = sqlite3.Row
        imported_rows = connection.execute(
            """
            SELECT s.name, r.event_course, r.event_id
            FROM results r
            JOIN swimmers s ON s.swimmer_id = r.swimmer_id
            JOIN swimmer_meets m ON m.swimmer_id = r.swimmer_id AND m.meet_id = r.meet_id
            WHERE m.meet_name = 'Multi Team Invite'
            ORDER BY s.name
            """
        ).fetchall()
        self.assertEqual([row["name"] for row in imported_rows], ["Alice Example", "Ben Sample", "Create Kid"])
        self.assertTrue(all(row["event_course"] == "Y" and row["event_id"] == "1|100|Y|1" for row in imported_rows))
        planned = connection.execute(
            "SELECT planned_meet_id, course FROM planned_meets WHERE name = 'Multi Team Invite'"
        ).fetchone()
        connection.close()
        self.assertEqual(planned["course"], "Y")

        meet_detail = client.get(f"/club/fmc/meets/{planned['planned_meet_id']}", follow_redirects=True)
        meet_detail_soup = BeautifulSoup(meet_detail.data, "html.parser")
        review_link = meet_detail_soup.select_one(".meet-result-file-list a")
        self.assertIsNotNone(review_link)
        self.assertIn(f"planned_meet_id={planned['planned_meet_id']}", review_link["href"])
        meet_review = client.get(review_link["href"])
        meet_review_soup = BeautifulSoup(meet_review.data, "html.parser")
        self.assertEqual(meet_review_soup.select_one(".import-hero h1").get_text(strip=True), "Review result upload")
        self.assertIsNotNone(meet_review_soup.select_one(".import-review-hero"))
        self.assertIsNone(meet_review_soup.select_one(".import-history"))
        self.assertNotIn("data-confirm-leave", meet_review_soup.select_one("a.page-back-button").attrs)
        self.assertIsNone(meet_review_soup.select_one(".import-complete"))
        self.assertIn(b"Connected to Multi Team Invite", meet_review.data)

        remembered_preview = client.get(f"/club/fmc/upload/review/{filename}")
        remembered_soup = BeautifulSoup(remembered_preview.data, "html.parser")
        remembered_selects = {
            select["aria-label"].removeprefix("Decision for "): select
            for select in remembered_soup.select('select[name^="decision_0_"]')
        }
        self.assertEqual(
            remembered_selects["Ben Sample"].select_one("option:checked")["value"],
            "match:2",
        )
        self.assertEqual(
            remembered_selects["Ignore Kid"].select_one("option:checked")["value"],
            "ignore",
        )
        self.assertEqual(
            remembered_selects["Unresolved Kid"].select_one("option:checked")["value"],
            "",
        )

        reprocess_submission(client, filename, csrf_token)
        second_import = confirm_review(client,
            data={"csrf_token": csrf_token, "filenames": filename, "mode_0": "club"},
            follow_redirects=False,
        )
        self.assertEqual(second_import.status_code, 302)
        connection = connect_test_db(self.db_path)
        result_count = connection.execute(
            """
            SELECT COUNT(*)
            FROM results r
            JOIN swimmer_meets m ON m.swimmer_id = r.swimmer_id AND m.meet_id = r.meet_id
            WHERE m.meet_name = 'Multi Team Invite'
            """
        ).fetchone()[0]
        connection.close()
        self.assertEqual(result_count, 3)

    def test_external_hy3_automatically_matches_club_swimmers_and_hides_other_teams(self) -> None:
        app = create_app(self.db_path)
        client = app.test_client()
        self._coach_login(client)
        csrf_token = self._csrf_token(client, "/club/fmc/upload/")
        file_data = "\n".join(
            (
                build_c1_line("HS01"),
                build_d1_line(
                    source_member_number="54321", last_name="Unknown", first_name="Zara",
                    preferred_name="", age="16", usaswimming_id="",
                ),
                build_d1_line(
                    source_member_number="12345", last_name="Example", first_name="Alice",
                    preferred_name="", age="14", usaswimming_id="",
                ),
                build_c1_line("UN-0"),
                build_d1_line(
                    source_member_number="67890", last_name="Independent", first_name="Una",
                    preferred_name="", age="15", usaswimming_id="",
                ),
            )
        ).encode("latin-1")
        preview_response = upload_review(client,
            data={"csrf_token": csrf_token, "hy3_files": (io.BytesIO(file_data), "school.hy3")},
            content_type="multipart/form-data",
        )
        self.assertEqual(preview_response.status_code, 200)
        self.assertIn(b"External or school meet", preview_response.data)
        self.assertIn(b"Club swimmers will be matched automatically", preview_response.data)
        self.assertIn(b"1 other-team swimmers ignored", preview_response.data)
        self.assertIn(b"1 UN-0 decision needed", preview_response.data)
        soup = BeautifulSoup(preview_response.data, "html.parser")
        filename = soup.select_one('input[name="filenames"]')["value"]
        decision_selects = soup.select('select[name^="decision_0_"]')
        self.assertEqual(len(decision_selects), 1)
        self.assertEqual(decision_selects[0]["aria-label"], "Decision for Una Independent")
        self.assertNotIn(b"Zara Unknown", preview_response.data)
        self.assertIsNotNone(soup.select_one(".import-review"))
        self.assertIsNone(soup.select_one(".import-team-codes"))

        first_import = confirm_review(client,
            data={
                "csrf_token": csrf_token,
                "filenames": filename,
                "mode_0": "external",
            },
            follow_redirects=False,
        )
        self.assertEqual(first_import.status_code, 302)
        self.assertIn("completed=", first_import.headers["Location"])
        summary = client.get(first_import.headers["Location"])
        self.assertEqual(summary.status_code, 200)
        self.assertIn(b"The results were added", summary.data)
        connection = connect_test_db(self.db_path)
        self.assertEqual(connection.execute("SELECT COUNT(*) FROM swimmers").fetchone()[0], 2)
        connection.close()
        self.assertEqual(client.get("/club/fmc/upload/confirm").status_code, 404)

    def test_quick_tour_replaces_groups_and_long_help_page(self) -> None:
        app = create_app(self.db_path)
        client = app.test_client()
        self._coach_login(client)

        tour_page = client.get("/club/fmc/help")
        self.assertEqual(tour_page.status_code, 200)
        soup = BeautifulSoup(tour_page.data, "html.parser")
        self.assertIsNotNone(soup.select_one(".quick-tour-page[x-data]"))
        self.assertEqual(len(soup.select(".quick-tour-card")), 5)
        self.assertIn(b"plan, import, review, share", tour_page.data)
        self.assertNotIn(b"Common Problems", tour_page.data)
        self.assertEqual(client.get("/club/fmc/groups").status_code, 404)
        self.assertEqual(client.get("/club/fmc/manage/groups").status_code, 404)

    def test_group_times_export_preserves_formatted_workbook(self) -> None:
        manager_email = "manager@fmcaquatic.com"
        manager_password = "ManagerPassword123!"
        insert_coach_account(
            self.db_path,
            email=manager_email,
            password_hash=generate_password_hash(manager_password),
            club_slug="fmc",
            is_active=1,
            role="admin",
        )

        connection = connect_test_db(self.db_path)
        try:
            connection.execute(
                """
                INSERT INTO swimmers (
                    swimmer_id, name, gender, hometown, swimmer_age,
                    roster_page, roster_url, swimmer_url, last_seen_at,
                    last_synced_at, last_error, usaswimming_id
                ) VALUES (3, '=SUM(1,1)', 'M', NULL, 12, 1, '', '', ?, ?, NULL, 'MALE1234567890')
                """,
                ("2026-03-28T12:00:00+00:00", "2026-03-28T12:00:00+00:00"),
            )
            connection.execute(
                """
                INSERT INTO swimmer_meets (
                    swimmer_id, meet_id, meet_name, meet_date, meet_url, source_url
                ) VALUES (3, 11, 'HPAC Sprint Fest', '2025-09-27', '', '')
                """
            )
            result_sql = """
                INSERT INTO results (
                    swimmer_id, meet_id, season_id, swimmer_age, event_age,
                    event_id, event_name, event_course, event_distance,
                    event_stroke, num_legs, round_name, time_text, time_seconds,
                    place_text, improvement_text, flags, result_url, source_url
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?, '', NULL, NULL, ?, '')
            """
            connection.execute(
                result_sql,
                (3, 11, 29, 12, "11-12", "1|100|Y|1", "100 Y Free", "Y", 100, "1", "Finals", "1:03.00", 63.0, "current-male"),
            )
            connection.execute(
                result_sql,
                (3, 11, 29, 12, "11-12", "1|50|Y|1", "50 Y Free", "Y", 50, "1", "Finals", "25.00", 25.0, "current-male-50"),
            )
            connection.executemany(
                """
                INSERT INTO swimmers (
                    swimmer_id, name, gender, hometown, swimmer_age,
                    roster_page, roster_url, swimmer_url, last_seen_at,
                    last_synced_at, last_error, usaswimming_id
                ) VALUES (?, ?, ?, NULL, ?, 1, '', '', ?, ?, NULL, ?)
                """,
                [
                    (4, "Girl Twelve", "F", 12, "2026-03-28T12:00:00+00:00", "2026-03-28T12:00:00+00:00", "GIRL1234567890"),
                    (5, "Boy Fifteen", "M", 15, "2026-03-28T12:00:00+00:00", "2026-03-28T12:00:00+00:00", "BOY151234567890"),
                    (6, "Boy Eleven", "M", 11, "2026-03-28T12:00:00+00:00", "2026-03-28T12:00:00+00:00", "BOY111234567890"),
                ],
            )
            connection.executemany(
                "INSERT INTO swimmer_meets (swimmer_id, meet_id, meet_name, meet_date, meet_url, source_url) VALUES (?, ?, ?, ?, '', '')",
                [
                    (4, 12, "Girls Age Test", "2025-09-28"),
                    (5, 13, "Boys Age Test", "2025-09-29"),
                    (6, 14, "Age Eleven Only", "2025-09-30"),
                ],
            )
            connection.execute(
                result_sql,
                (4, 12, 29, 12, "11-12", "1|100|Y|1", "100 Y Free", "Y", 100, "1", "Prelims", "1:05.00", 65.0, "current-female-12"),
            )
            connection.execute(
                result_sql,
                (5, 13, 29, 15, "15-16", "1|100|Y|1", "100 Y Free", "Y", 100, "1", "Prelims", "55.00", 55.0, "current-male-15"),
            )
            connection.execute(
                result_sql,
                (6, 14, 29, 11, "11-12", "1|100|Y|1", "100 Y Free", "Y", 100, "1", "Prelims", "1:09.00", 69.0, "current-male-11"),
            )
            connection.commit()
            self._add_roster_members(connection, (3, 4, 5, 6), season_id=29, course_type="short")
        finally:
            connection.close()

        app = create_app(self.db_path)
        client = app.test_client()

        self._coach_login_custom(client, club_slug="fmc", email=manager_email, password=manager_password)
        manage_page = client.get("/club/fmc/manage")
        self.assertEqual(manage_page.status_code, 200)
        self.assertNotIn(b"Full club export", manage_page.data)
        self.assertEqual(client.post("/club/fmc/manage/export").status_code, 404)

        csrf_token = self._csrf_token(client, "/club/fmc/team-results/group-sheet")
        xlsx_response = client.post(
            "/club/fmc/spreadsheet/export/results/xlsx",
            data={
                "csrf_token": csrf_token,
                "season_id": "29",
                "gender": "M",
                "age_group": "12",
                "course": "Y",
            },
        )
        self.assertEqual(xlsx_response.status_code, 200)
        self.assertIn("attachment", xlsx_response.headers["Content-Disposition"])

        workbook = load_workbook(io.BytesIO(xlsx_response.data), data_only=False)
        self.assertEqual(workbook.sheetnames, ["Boys 11", "Boys 12", "Girls 12", "Boys 15", "Girls 15"])

        selected_group_response = client.post(
            "/club/fmc/spreadsheet/export/results/xlsx",
            data={
                "csrf_token": csrf_token,
                "season_id": "29",
                "gender": "M",
                "age_group": "12",
                "course": "Y",
                "export_group": ["M|12", "F|12"],
            },
        )
        self.assertEqual(selected_group_response.status_code, 200)
        selected_workbook = load_workbook(io.BytesIO(selected_group_response.data))
        self.assertEqual(selected_workbook.sheetnames, ["Boys 12", "Girls 12"])

        selected_csv_response = client.post(
            "/club/fmc/spreadsheet/export/results/csv",
            data={
                "csrf_token": csrf_token,
                "season_id": "29",
                "gender": "M",
                "age_group": "12",
                "course": "Y",
                "export_group": ["M|12", "F|12"],
            },
        )
        self.assertEqual(selected_csv_response.status_code, 200)
        with ZipFile(io.BytesIO(selected_csv_response.data)) as archive:
            self.assertEqual(archive.namelist(), ["Boys 12.csv", "Girls 12.csv"])

        boys_sheet = workbook["Boys 12"]
        for worksheet in workbook.worksheets:
            standard_labels = [row[1].value for row in worksheet.iter_rows() if row[1].value in ACHIEVEMENT_COLORS]
            self.assertEqual(standard_labels, list(ACHIEVEMENT_COLORS))
        boys_name_cells = [cell.value for row in boys_sheet.iter_rows() for cell in row if cell.column == 1]
        self.assertIn("'=SUM(1,1)", boys_name_cells)
        boys_header_row = next(row for row in boys_sheet.iter_rows() if row[0].value == "Athlete")
        boys_event_columns = {cell.value: cell.column for cell in boys_header_row}
        self.assertTrue(boys_sheet.cell(1, boys_event_columns["100 FR"]).font.bold)
        for label, color in ACHIEVEMENT_COLORS.items():
            standard_row = next(row for row in boys_sheet.iter_rows() if row[1].value == label)
            self.assertEqual(standard_row[boys_event_columns["100 FR"] - 1].fill.fgColor.rgb, f"00{color[1:]}")
        regional_row = next(row for row in boys_sheet.iter_rows() if str(row[1].value).startswith("Regionals"))
        age_groups_row = next(row for row in boys_sheet.iter_rows() if str(row[1].value).startswith("Age Groups"))
        self.assertTrue(regional_row[1].font.italic)
        self.assertTrue(age_groups_row[1].font.bold)
        self.assertEqual(age_groups_row[boys_event_columns["100 FR"] - 1].fill.fgColor.rgb, "00000000")
        boys_best_row = next(row for row in boys_sheet.iter_rows() if row[1].value == "Previous Best")
        self.assertEqual(boys_best_row[0].border.top.style, "double")
        self.assertEqual(boys_best_row[0].border.bottom.style, "double")
        self.assertEqual(boys_best_row[1].border.right.style, "medium")
        current_meet_row = next(row for row in boys_sheet.iter_rows() if row[1].value == "HPAC Sprint Fest")
        self.assertEqual(current_meet_row[boys_event_columns["100 FR"] - 1].value, "1:03.00")
        self.assertTrue(current_meet_row[boys_event_columns["100 FR"] - 1].font.italic)
        self.assertFalse(current_meet_row[boys_event_columns["100 FR"] - 1].font.bold)
        self.assertTrue(current_meet_row[boys_event_columns["50 FR"] - 1].font.bold)
        self.assertFalse(current_meet_row[boys_event_columns["50 FR"] - 1].font.italic)
        self.assertNotIn(
            "HPAC Sprint Fest",
            [row[1].value for row in workbook["Girls 12"].iter_rows()],
        )
        self.assertNotIn(
            "HPAC Sprint Fest",
            [row[1].value for row in workbook["Boys 15"].iter_rows()],
        )
        self.assertIn(
            "Age Eleven Only",
            [row[1].value for row in workbook["Boys 11"].iter_rows()],
        )
        self.assertIn(
            "Age Eleven Only",
            [row[1].value for row in workbook["Boys 12"].iter_rows()],
        )
        self.assertEqual(boys_sheet.freeze_panes, f"C{boys_header_row[0].row + 1}")
        self.assertFalse(boys_sheet.sheet_view.showGridLines)

        csv_response = client.post(
            "/club/fmc/spreadsheet/export/results/csv",
            data={
                "csrf_token": csrf_token,
                "season_id": "29",
                "gender": "M",
                "age_group": "12",
                "course": "Y",
            },
        )
        self.assertEqual(csv_response.status_code, 200)
        boys_csv = csv_response.data.decode("utf-8-sig")
        self.assertIn("'=SUM(1,1)", boys_csv)
        self.assertIn("Previous Best", boys_csv)
        self.assertIn("1:03.00", boys_csv)
        self.assertNotIn("1:03.00 F", boys_csv)

    def test_limited_coach_scope_restricts_view_share_and_upload(self) -> None:
        limited_email = "limited@fmcaquatic.com"
        limited_password = "ScopedPassword123!"
        insert_coach_account(
            self.db_path,
            email=limited_email,
            password_hash=generate_password_hash(limited_password),
            club_slug="fmc",
            is_active=1,
            role="coach",
            scope_can_view=1,
            scope_can_share=0,
            scope_can_upload=0,
            scope_can_manage_meets=0,
            scope_gender="M",
            scope_age_group="11-12",
        )

        app = create_app(self.db_path)
        client = app.test_client()
        self._coach_login_custom(client, club_slug="fmc", email=limited_email, password=limited_password)

        swimmers_response = client.get("/club/fmc/api/v1/athletes?gender=F&age_group=15-16")
        self.assertEqual(swimmers_response.status_code, 200)
        self.assertEqual(response_data(swimmers_response)["swimmers"], [])

        options_response = client.get("/club/fmc/api/v1/reports/group-times/options")
        self.assertEqual(options_response.status_code, 200)
        options_payload = response_data(options_response)
        self.assertEqual(options_payload["genders"], [{"value": "M", "label": "Male"}])
        self.assertEqual(options_payload["age_groups"], ["11-12"])

        roster_response = client.get("/club/fmc/roster")
        self.assertEqual(roster_response.status_code, 200)
        self.assertNotIn(b"Alice Example", roster_response.data)

        csrf_token = self._csrf_token(client, "/club/fmc/team-results/group-sheet")
        export_response = client.post(
            "/club/fmc/spreadsheet/export/results/csv",
            data={
                "csrf_token": csrf_token,
                "season_id": "29",
                "gender": "F",
                "age_group": "15-16",
                "course": "Y",
            },
        )
        self.assertEqual(export_response.status_code, 200)
        self.assertTrue(export_response.data.decode("utf-8-sig").startswith("2025-2026 Short Course,M,11-12,SCY"))
        all_groups = client.get("/club/fmc/api/v1/reports/group-times?season=29:Y&gender=&age_group=15-16").get_json()["data"]
        self.assertEqual(all_groups["filters"]["gender"], "M")
        self.assertEqual(all_groups["filters"]["age_groups"], ["11-12"])
        self.assertTrue(all(row["gender"] == "M" for row in all_groups["athletes"]))
        self.assertIn("2025-2026_Short_Course-M-11-12-Y.csv", export_response.headers["Content-Disposition"])

        group_page = client.get("/club/fmc/team-results/group-sheet")
        group_soup = BeautifulSoup(group_page.data, "html.parser")
        self.assertIsNone(group_soup.find("button", string="Edit entries"))

        share_page = client.get("/club/fmc/share-links")
        self.assertEqual(share_page.status_code, 403)

        upload_page = client.get("/club/fmc/upload/")
        self.assertEqual(upload_page.status_code, 403)

        meets_page = client.get("/club/fmc/meets")
        self.assertEqual(meets_page.status_code, 403)
        self.assertIn(b"does not have permission", meets_page.data)

        self.assertEqual(client.get("/club/fmc/groups").status_code, 404)

    def test_coach_session_refreshes_permissions_and_deleted_accounts(self) -> None:
        email = "refresh@fmcaquatic.com"
        password = "RefreshPassword123!"
        insert_coach_account(
            self.db_path,
            email=email,
            password_hash=generate_password_hash(password),
            club_slug="fmc",
            is_active=1,
        )
        app = create_app(self.db_path)
        client = app.test_client()
        self._coach_login_custom(client, club_slug="fmc", email=email, password=password)
        self.assertEqual(client.get("/club/fmc/upload/").status_code, 200)

        connection = connect_test_db(self.db_path)
        try:
            connection.execute(
                "UPDATE coach_accounts SET scope_can_upload = 0 WHERE email = ? AND club_slug = ?",
                (email, "fmc"),
            )
            connection.commit()
        finally:
            connection.close()
        self.assertEqual(client.get("/club/fmc/upload/").status_code, 403)

        connection = connect_test_db(self.db_path)
        try:
            connection.execute(
                "DELETE FROM coach_accounts WHERE email = ? AND club_slug = ?",
                (email, "fmc"),
            )
            connection.commit()
        finally:
            connection.close()
        response = client.get("/club/fmc/spreadsheet", follow_redirects=False)
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login", response.headers.get("Location", ""))

    def test_inactive_verified_admin_account_is_read_only(self) -> None:
        email = "pending-admin@fmcaquatic.com"
        password = "PendingAdmin123!"
        insert_coach_account(
            self.db_path,
            email=email,
            password_hash=generate_password_hash(password),
            club_slug="fmc",
            is_active=0,
            approved_at=None,
            role="admin",
        )
        connection = connect_test_db(self.db_path)
        try:
            connection.execute(
                "UPDATE coach_accounts SET email_verified_at = ? WHERE email = ? AND club_slug = ?",
                ("2026-07-31T00:00:00+00:00", email, "fmc"),
            )
            connection.commit()
        finally:
            connection.close()

        app = create_app(self.db_path)
        client = app.test_client()
        self._coach_login_custom(client, club_slug="fmc", email=email, password=password)
        self.assertEqual(client.get("/club/fmc/spreadsheet").status_code, 200)
        self.assertEqual(client.get("/club/fmc/manage").status_code, 403)
        self.assertEqual(client.get("/club/fmc/upload/").status_code, 403)

    def test_database_owner_session_is_revoked_after_demotion(self) -> None:
        email = "demote-owner@fmcaquatic.com"
        password = "DemoteOwner123!"
        insert_coach_account(
            self.db_path,
            email=email,
            password_hash=generate_password_hash(password),
            club_slug="fmc",
            is_active=1,
            role="owner",
        )
        app = create_app(self.db_path)
        client = app.test_client()
        csrf_token = self._csrf_token(client, "/admin/login")
        response = client.post(
            "/admin/login",
            data={"csrf_token": csrf_token, "email": email, "password": password},
            follow_redirects=False,
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(client.get("/admin/diagnostics").status_code, 200)

        connection = connect_test_db(self.db_path)
        try:
            connection.execute(
                "UPDATE coach_accounts SET role = 'admin' WHERE email = ? AND club_slug = ?",
                (email, "fmc"),
            )
            connection.commit()
        finally:
            connection.close()
        revoked = client.get("/admin/diagnostics", follow_redirects=False)
        self.assertEqual(revoked.status_code, 302)
        self.assertIn("/admin/login", revoked.headers.get("Location", ""))

    def test_owner_can_open_fmc_and_rise_without_forced_login(self) -> None:
        admin_email = "owner@example.com"
        admin_password = "OwnerPassword123!"
        login_file = Path(self.tmpdir.name) / "mylogin.txt"
        write_admin_login_file(
            login_file,
            email=admin_email,
            password_hash=generate_password_hash(admin_password),
        )

        previous = os.environ.get("SWIMRESULTS_ADMIN_LOGIN_FILE")
        os.environ["SWIMRESULTS_ADMIN_LOGIN_FILE"] = str(login_file)
        try:
            app = create_app(self.db_path)
            client = app.test_client()

            csrf_token = self._csrf_token(client, "/admin/login")
            login_response = client.post(
                "/admin/login",
                data={"csrf_token": csrf_token, "email": admin_email, "password": admin_password},
                follow_redirects=False,
            )
            self.assertEqual(login_response.status_code, 302)

            fmc_page = client.get("/club/fmc/", follow_redirects=False)
            rise_page = client.get("/club/rise/", follow_redirects=False)
            fmc_prefixed_api = client.get("/club/fmc/api/v1/athletes", follow_redirects=False)
            fmc_bare_api = client.get("/api/v1/athletes", follow_redirects=False)

            self.assertEqual(fmc_page.status_code, 200)
            self.assertEqual(rise_page.status_code, 200)
            self.assertEqual(fmc_prefixed_api.status_code, 200)
            self.assertEqual(fmc_bare_api.status_code, 404)
            self.assertEqual(fmc_bare_api.json["error"]["code"], "not_found")
            self.assertNotIn("/club/fmc/login", (fmc_page.headers.get("Location") or ""))
            self.assertNotIn("/club/rise/login", (rise_page.headers.get("Location") or ""))

            rise_prefixed_api = client.get("/club/rise/api/v1/athletes", follow_redirects=False)
            rise_bare_api = client.get("/api/v1/athletes", follow_redirects=False)
            self.assertEqual(rise_prefixed_api.status_code, 200)
            self.assertEqual(rise_bare_api.status_code, 404)
            self.assertEqual(rise_bare_api.json["error"]["code"], "not_found")
        finally:
            if previous is None:
                os.environ.pop("SWIMRESULTS_ADMIN_LOGIN_FILE", None)
            else:
                os.environ["SWIMRESULTS_ADMIN_LOGIN_FILE"] = previous


if __name__ == "__main__":
    unittest.main()
