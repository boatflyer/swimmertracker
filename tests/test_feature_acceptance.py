from __future__ import annotations

from tests._query_helpers import response_data

import re
import unittest

from tests import test_webapp as webapp_fixture


class FeatureAcceptanceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.fixture = webapp_fixture.WebAppTests(methodName="runTest")
        self.fixture.setUp()
        self.app = webapp_fixture.create_app(self.fixture.db_path)

    def tearDown(self) -> None:
        self.fixture.tearDown()

    def test_logout_ends_coach_access(self) -> None:
        client = self.app.test_client()
        self.fixture._coach_login(client)

        self.assertEqual(client.get("/club/fmc/").status_code, 200)
        self.assertEqual(client.get("/club/fmc/api/v1/athletes").status_code, 200)

        logout = client.get("/club/fmc/logout", follow_redirects=False)

        self.assertEqual(logout.status_code, 302)
        self.assertEqual(logout.headers["Location"], "/login")
        self.assertEqual(client.get("/club/fmc/api/v1/athletes").status_code, 401)
        club_page = client.get("/club/fmc/", follow_redirects=False)
        self.assertEqual(club_page.status_code, 200)
        self.assertIn("From meet file to every swimmer’s times.".encode(), club_page.data)
        self.assertNotIn(b"<table", club_page.data)
        self.assertNotIn(b"Log out", club_page.data)

    def test_revoking_a_family_link_ends_current_and_future_access(self) -> None:
        coach = self.app.test_client()
        self.fixture._coach_login(coach)
        csrf_token = self.fixture._csrf_token(coach, "/club/fmc/share-links")

        created = coach.post(
            "/club/fmc/share-links",
            data={
                "csrf_token": csrf_token,
                "label": "Acceptance Family",
                "expires_option": "7d",
                "share_scope": "results_page",
            },
            follow_redirects=False,
        )
        self.assertEqual(created.status_code, 303)
        match = re.search(r"created=(\d+)$", created.headers["Location"])
        self.assertIsNotNone(match)
        share_link_id = int(match.group(1))

        management_page = coach.get(created.headers["Location"])
        share_match = re.search(
            r"/club/fmc/share/access/[A-Za-z0-9_-]+",
            management_page.get_data(as_text=True),
        )
        self.assertIsNotNone(share_match)
        share_path = share_match.group(0)

        family = self.app.test_client()
        opened = family.get(share_path, follow_redirects=False)
        self.assertEqual(opened.status_code, 302)
        family_results = family.get("/club/fmc/api/v1/athletes")
        self.assertEqual(family_results.status_code, 200)
        self.assertIn("Alice Example", [row["name"] for row in response_data(family_results)["swimmers"]])

        revoked = coach.post(
            f"/club/fmc/share-links/{share_link_id}/revoke",
            data={"csrf_token": csrf_token},
            follow_redirects=True,
        )
        self.assertEqual(revoked.status_code, 200)
        self.assertIn(b"Acceptance Family", revoked.data)
        self.assertIn(b"Inactive", revoked.data)

        self.assertEqual(family.get("/club/fmc/api/v1/athletes").status_code, 401)
        self.assertEqual(self.app.test_client().get(share_path).status_code, 403)
        self.assertEqual(coach.get("/club/fmc/api/v1/athletes").status_code, 200)

    def test_missing_pages_return_recoverable_user_and_api_errors(self) -> None:
        page_response = self.app.test_client().get("/club/fmc/not-a-real-page")

        self.assertEqual(page_response.status_code, 404)
        self.assertIn(b"Page not found", page_response.data)
        self.assertIn(b"Club Selection", page_response.data)
        self.assertNotIn(b"Traceback", page_response.data)

        api_response = self.app.test_client().get("/club/fmc/api/not-a-real-endpoint")
        self.assertEqual(api_response.status_code, 404)
        self.assertEqual(api_response.get_json()["error"], "Not found")
