from __future__ import annotations

import unittest
from datetime import UTC, datetime, timedelta

from werkzeug.security import generate_password_hash

from auth.service import (
    build_parent_permissions,
    can_activate_share_link,
    hash_share_token,
    is_bounded_auth_password,
    is_expired,
    is_share_link_active,
    is_valid_auth_email,
    normalize_parent_share_scope,
    verify_coach_credentials,
)
from shared.constants import PARENT_SHARE_SCOPE_RESULTS_PAGE, PARENT_SHARE_SCOPE_SPREADSHEET_GROUP


class AuthServiceTests(unittest.TestCase):
    def test_hash_share_token_is_sha256(self) -> None:
        self.assertEqual(
            hash_share_token("abc"),
            "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
        )

    def test_is_expired_for_none_and_future(self) -> None:
        self.assertTrue(is_expired(None))
        future = (datetime.now(UTC) + timedelta(hours=1)).isoformat()
        self.assertFalse(is_expired(future))

    def test_share_link_activity_ignores_removed_usage_limits(self) -> None:
        active_row = {
            "revoked_at": None,
            "expires_at": (datetime.now(UTC) + timedelta(hours=1)).isoformat(),
        }

        self.assertTrue(is_share_link_active(active_row))
        self.assertTrue(can_activate_share_link(active_row))

    def test_normalize_parent_share_scope_defaults_invalid(self) -> None:
        self.assertEqual(normalize_parent_share_scope("unknown"), PARENT_SHARE_SCOPE_RESULTS_PAGE)
        self.assertEqual(normalize_parent_share_scope(PARENT_SHARE_SCOPE_SPREADSHEET_GROUP), PARENT_SHARE_SCOPE_SPREADSHEET_GROUP)

    def test_build_parent_permissions(self) -> None:
        row = {
            "share_link_id": 7,
            "share_scope": PARENT_SHARE_SCOPE_SPREADSHEET_GROUP,
            "allowed_season_id": "29",
            "allowed_gender": "F",
            "allowed_age_group": "13-14",
        }
        permissions = build_parent_permissions(row)
        self.assertEqual(permissions["share_link_id"], 7)
        self.assertEqual(permissions["scope"], PARENT_SHARE_SCOPE_SPREADSHEET_GROUP)
        self.assertEqual(permissions["allowed_season_id"], 29)
        self.assertEqual(permissions["allowed_gender"], "F")
        self.assertEqual(permissions["allowed_age_group"], "13-14")

    def test_verify_coach_credentials(self) -> None:
        password_hash = generate_password_hash("secret123")
        self.assertTrue(
            verify_coach_credentials(
                "coach@example.com",
                "secret123",
                coach_login_email="coach@example.com",
                coach_login_password_hash=password_hash,
            )
        )
        self.assertFalse(
            verify_coach_credentials(
                "coach@example.com",
                "wrong",
                coach_login_email="coach@example.com",
                coach_login_password_hash=password_hash,
            )
        )

    def test_auth_input_bounds(self) -> None:
        self.assertTrue(is_valid_auth_email("coach+group@fmcaquatic.com"))
        self.assertFalse(is_valid_auth_email("@fmcaquatic.com"))
        self.assertFalse(is_valid_auth_email("coach@-invalid.example"))
        self.assertTrue(is_bounded_auth_password("x" * 128))
        self.assertFalse(is_bounded_auth_password("x" * 129))


if __name__ == "__main__":
    unittest.main()
