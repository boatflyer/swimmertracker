from __future__ import annotations

import sqlite3
import unittest
from datetime import UTC, datetime

from auth.repository import (
    create_share_link,
    fetch_share_link_by_id,
    fetch_share_link_by_token_hash,
    increment_share_link_usage,
    list_share_links,
    revoke_share_link,
)
from tests._test_data import connect_test_db


class AuthRepositoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.connection = connect_test_db(":memory:")
        self.connection.row_factory = sqlite3.Row

    def tearDown(self) -> None:
        self.connection.close()

    def test_create_and_fetch_share_link(self) -> None:
        now = datetime.now(UTC).isoformat()
        share_link_id = create_share_link(
            self.connection,
            token_hash="token-hash-1",
            token_plaintext="token-plain-1",
            label="Parents",
            created_by="coach@example.com",
            created_at=now,
            expires_at=now,
            share_scope="results_page",
            allowed_season_id=None,
            allowed_gender="",
            allowed_age_group="",
        )

        by_id = fetch_share_link_by_id(self.connection, share_link_id)
        by_token = fetch_share_link_by_token_hash(self.connection, "token-hash-1")

        self.assertIsNotNone(by_id)
        self.assertIsNotNone(by_token)
        assert by_id is not None
        assert by_token is not None
        self.assertEqual(by_id["share_link_id"], share_link_id)
        self.assertEqual(by_token["label"], "Parents")

    def test_increment_and_revoke_share_link(self) -> None:
        now = datetime.now(UTC).isoformat()
        share_link_id = create_share_link(
            self.connection,
            token_hash="token-hash-2",
            token_plaintext="token-plain-2",
            label="Spreadsheet",
            created_by="coach@example.com",
            created_at=now,
            expires_at=now,
            share_scope="spreadsheet_all",
            allowed_season_id=None,
            allowed_gender="",
            allowed_age_group="",
        )

        increment_share_link_usage(self.connection, share_link_id, used_at=now)
        row = fetch_share_link_by_id(self.connection, share_link_id)
        assert row is not None
        self.assertEqual(row["last_used_at"], now)

        revoke_share_link(self.connection, share_link_id, revoked_at=now)
        row = fetch_share_link_by_id(self.connection, share_link_id)
        assert row is not None
        self.assertEqual(row["revoked_at"], now)

    def test_list_share_links_returns_rows(self) -> None:
        now = datetime.now(UTC).isoformat()
        create_share_link(
            self.connection,
            token_hash="token-hash-3",
            token_plaintext="token-plain-3",
            label="A",
            created_by="coach@example.com",
            created_at=now,
            expires_at=now,
            share_scope="results_page",
            allowed_season_id=None,
            allowed_gender="",
            allowed_age_group="",
        )
        rows = list_share_links(self.connection)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["label"], "A")


if __name__ == "__main__":
    unittest.main()
