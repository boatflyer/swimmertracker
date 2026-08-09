from __future__ import annotations

import sqlite3
import unittest

from spreadsheet.service import build_spreadsheet_payload


class SpreadsheetServiceTests(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
