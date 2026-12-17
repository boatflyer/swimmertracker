from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZIP_DEFLATED, ZipFile

from swimresults.athletes.rosters.file import parse_roster_file, roster_summary
from tests._synthetic_roster import write_roster


class RosterFileTests(unittest.TestCase):
    def test_parse_xlsx_roster(self) -> None:
        with TemporaryDirectory() as tmpdir:
            members = parse_roster_file(write_roster(Path(tmpdir) / "roster.xlsx"))

        self.assertEqual(len(members), 305)
        self.assertEqual(members[0].full_name, "Swimmer1 Example")
        self.assertEqual(members[0].birthday, "2012-01-01")
        self.assertEqual(members[0].id_card_number, "A0000000000001")
        self.assertEqual(roster_summary(members)["swimmers"], 284)

    def test_parse_same_format_csv(self) -> None:
        with TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "roster.csv"
            path.write_text(
                "\n".join(
                    [
                        "Age,Birthday,Gender,ID Card #,Memb. First Name,Memb. Last Name,Roster",
                        "12,08/06/2014,M,A0000000000001,Casey,Example,11 and 12 Red",
                        "35,01/01/1991,M,,Jamie,Example,Coaches",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )

            members = parse_roster_file(path)

        self.assertEqual([member.full_name for member in members], ["Casey Example", "Jamie Example"])
        self.assertTrue(members[0].is_swimmer)
        self.assertFalse(members[1].is_swimmer)
        self.assertEqual(members[0].birthday, "2014-08-06")

    def test_strict_identity_accepts_the_five_required_columns(self) -> None:
        with TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "season-roster.csv"
            path.write_text(
                "First Name,Last Name,DOB,Gender,USA Swimming ID\n"
                "Casey,Example,2014-08-06,M,A0000000000001\n",
                encoding="utf-8",
            )

            members = parse_roster_file(
                path,
                swimmers_only=True,
                strict_identity=True,
            )

        self.assertEqual(len(members), 1)
        self.assertEqual(members[0].full_name, "Casey Example")
        self.assertEqual(members[0].id_card_number, "A0000000000001")
        self.assertIsNone(members[0].age)
        self.assertEqual(members[0].roster, "")

    def test_rejects_xlsx_that_expands_past_safety_limit(self) -> None:
        with TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "oversized.xlsx"
            with ZipFile(path, "w", compression=ZIP_DEFLATED) as archive:
                archive.writestr("xl/sharedStrings.xml", b"x" * 101)
            with patch("swimresults.athletes.rosters.file.MAX_XLSX_UNCOMPRESSED_BYTES", 100):
                with self.assertRaisesRegex(ValueError, "32 MB safety limit"):
                    parse_roster_file(path)

    def test_rejects_malformed_xlsx_as_a_validation_error(self) -> None:
        with TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "malformed.xlsx"
            path.write_bytes(b"not a zip archive")

            with self.assertRaisesRegex(ValueError, "not a valid .xlsx file"):
                parse_roster_file(path)

    def test_rejects_xlsx_with_unsafe_compression_ratio(self) -> None:
        with TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "compressed.xlsx"
            with ZipFile(path, "w", compression=ZIP_DEFLATED) as archive:
                archive.writestr("xl/sharedStrings.xml", b"x" * (2 * 1024 * 1024))
            with patch("swimresults.athletes.rosters.file.MAX_XLSX_COMPRESSION_RATIO", 1):
                with self.assertRaisesRegex(ValueError, "unsafe compression ratio"):
                    parse_roster_file(path)

    def test_rejects_csv_with_too_many_rows(self) -> None:
        with TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "roster.csv"
            path.write_text(
                "Age,Birthday,Gender,Memb. First Name,Memb. Last Name,Roster\n"
                "12,08/06/2014,M,Casey,Example,Red\n"
                "13,08/06/2012,F,Alice,Example,Blue\n",
                encoding="utf-8",
            )
            with patch("swimresults.athletes.rosters.file.MAX_ROSTER_ROWS", 1):
                with self.assertRaisesRegex(ValueError, "limited to 1 data rows"):
                    parse_roster_file(path)


if __name__ == "__main__":
    unittest.main()
