import unittest
from io import BytesIO
from pathlib import Path
import sqlite3

import pytest

from swimresults.results.standards.importer import (
    ILLINOIS_SOURCES, ILLINOIS_SENIOR_SOURCES, fetch_pdf_text,
    normalize_illinois_event_for_lookup,
    parse_illinois_senior_text, parse_illinois_text, parse_national_text,
)
from swimresults.results.standards.repository import COLUMNS
from swimresults.shared.paths import DEFAULT_STANDARDS_DB_PATH


class StandardsParsingTests(unittest.TestCase):
    def test_parse_national_text(self) -> None:
        text = """
        USA Swimming 2024-2028 Motivational Standards
        B BB A AA AAA AAAA AAAA AAA AA A BB B
        11-12 Girls Event 11-12 Boys
        33.99 * 31.69 * 29.29 * 28.09 * 26.99 * 25.79 * 50 FR SCY 24.59 * 25.79 * 26.99 * 28.09 * 30.49 * 32.79 *
        """
        rows = parse_national_text(text)
        self.assertEqual(len(rows), 12)
        self.assertEqual(rows[0]["age_group"], "11-12")
        self.assertEqual(rows[0]["gender"], "Female")
        self.assertEqual(rows[0]["event"], "50 FR")
        self.assertEqual(rows[0]["course"], "SCY")
        self.assertEqual(rows[0]["standard"], "B")
        self.assertEqual(rows[-1]["gender"], "Male")
        self.assertEqual(rows[-1]["standard"], "B")

    def test_parse_illinois_text(self) -> None:
        text = """
        GIRLS BOYSLCM SCM SCY 10 and Under SCY SCM LCM10 9&U 10 9&U 10 9&U 9&U 10 9&U 10 9&U 10
        :39.99 :41.69 :37.59 :41.19 :34.69 :37.39 50 Free :36.09 :34.69 :39.79 :38.09 :41.69 :39.89
        """
        rows = parse_illinois_text(
            text=text,
            source_name="illinois_regional_standards_2025_2026",
            source_url="https://example.com/regional.pdf",
            meet_level="regional",
        )
        self.assertEqual(len(rows), 12)
        self.assertEqual(rows[0]["gender"], "Female")
        self.assertEqual(rows[0]["course"], "LCM")
        self.assertEqual(rows[0]["age_group"], "10")
        self.assertEqual(rows[0]["event"], "50 Free")
        self.assertEqual(rows[-1]["gender"], "Male")
        self.assertEqual(rows[-1]["course"], "LCM")
        self.assertEqual(rows[-1]["age_group"], "10")

    def test_parse_illinois_text_handles_glued_event_rows(self) -> None:
        text = """
        LCM SCM SCY 11&12 SCY SCM LCM12 11 12 11 12 11 11 12 11 12 11 12
        1:43.19 1:47.29 1:33.69 1:34.89 1:26.39 1:30.59 100 Breast1:32.59 1:27.09 1:36.79 1:33.19 1:48.19 1:44.19
        """
        rows = parse_illinois_text(
            text=text,
            source_name="illinois_regional_standards_2025_2026",
            source_url="https://example.com/regional.pdf",
            meet_level="regional",
        )
        self.assertEqual(len(rows), 12)
        self.assertEqual(rows[0]["event"], "100 Breast")
        self.assertEqual(rows[-1]["event"], "100 Breast")

    def test_parse_illinois_text_handles_short_100_im_rows(self) -> None:
        text = """
        LCM SCM SCY 10 and Under SCY SCM LCM10 9&U 10 9&U 10 9&U 9&U 10 9&U 10 9&U 10
        1:37.09 1:42.49 1:27.69 1:36.79 100 IM 1:35.59 1:27.79 1:40.19 1:35.49
        """
        rows = parse_illinois_text(
            text=text,
            source_name="illinois_regional_standards_2025_2026",
            source_url="https://example.com/regional.pdf",
            meet_level="regional",
        )
        self.assertEqual(len(rows), 8)
        self.assertEqual({row["course"] for row in rows}, {"SCM", "SCY"})
        self.assertEqual({row["event"] for row in rows}, {"100 IM"})

    def test_parse_illinois_text_splits_combined_free_events_by_course(self) -> None:
        text = """
        LCM SCM SCY 13&14 SCY SCM LCM14 13 14 13 14 13 13 14 13 14 13 14
        21:03.3923:21.1920:41.4922:29.9920:44.4922:32.691500/1650 Free21:28.3920:10.9921:26.9920:20.0922:16.1920:42.09
        """
        rows = parse_illinois_text(
            text=text,
            source_name="illinois_regional_standards_2025_2026",
            source_url="https://example.com/regional.pdf",
            meet_level="regional",
        )
        self.assertEqual(len(rows), 12)
        scy_events = {row["event"] for row in rows if row["course"] == "SCY"}
        non_scy_events = {row["event"] for row in rows if row["course"] != "SCY"}
        self.assertEqual(scy_events, {"1650 Free"})
        self.assertEqual(non_scy_events, {"1500 Free"})

    def test_parse_illinois_senior_text_keeps_winter_championship_and_regional_levels(self) -> None:
        text = """
        2027 SENIOR CHAMPIONSHIPS
        53.39 59.29 1:01.59 50 Freestyle 48.49 53.89 56.09
        2027 REGIONAL CHAMPIONSHIPS
        59.09 1:05.49 1:08.19 50 Freestyle 54.19 1:00.19 1:02.69
        """
        rows = parse_illinois_senior_text(
            text,
            source_name="illinois_winter_senior_standards_2025_2026",
            source_url="https://example.com/winter.pdf",
            season="winter",
            source_season="2025-2026",
        )
        self.assertEqual(len(rows), 12)
        self.assertEqual({row["age_group"] for row in rows}, {"15-18"})
        self.assertEqual(
            {row["meet_level"] for row in rows},
            {"winter_senior_champs", "winter_senior_regional"},
        )
        self.assertEqual({row["source_season"] for row in rows}, {"2025-2026"})
        female_scy = next(
            row
            for row in rows
            if row["gender"] == "Female"
            and row["course"] == "SCY"
            and row["meet_level"] == "winter_senior_champs"
        )
        self.assertEqual(female_scy["event"], "50 Free")
        self.assertEqual(female_scy["time"], "1:01.59")


@pytest.mark.parametrize("name,source,count", [
    ("regional", ILLINOIS_SOURCES[0], 556),
    ("age_group", ILLINOIS_SOURCES[1], 544),
    ("winter", ILLINOIS_SENIOR_SOURCES[0], 204),
    ("summer", ILLINOIS_SENIOR_SOURCES[1], 204),
])
def test_published_2026_2027_tables_match_complete_packaged_reference(name, source, count):
    text = (Path(__file__).parent / "fixtures" / "standards_2026_2027" / f"{name}.txt").read_text()
    args = {"source_name": source["name"], "source_url": source["url"], "source_season": source["source_season"], "applies_from_season": source["applies_from_season"], "applies_through_season": source["applies_through_season"]}
    rows = (parse_illinois_text(text, **args, meet_level=source["meet_level"])
            if "meet_level" in source else parse_illinois_senior_text(text, **args, season=source["season"]))
    assert len(rows) == count
    assert {row["source_season"] for row in rows} == {"2026-2027"}
    assert {row["course"] for row in rows} == {"SCY", "SCM", "LCM"}
    assert {row["gender"] for row in rows} == {"Female", "Male"}
    keys = {(row["age_group"], row["gender"], row["course"], row["event"], row["meet_level"]) for row in rows}
    assert len(keys) == count
    for age in (("13", "14") if "meet_level" in source else ("15-18",)):
        for gender in ("Female", "Male"):
            for course in ("SCY", "SCM", "LCM"):
                for stroke in ("Back", "Breast", "Fly"):
                    assert any(row["age_group"] == age and row["gender"] == gender and row["course"] == course and row["event"] == f"50 {stroke}" for row in rows)
    expected = {tuple(float(row["seconds"]) if col == "seconds" else {**row, "family": "illinois", "event": normalize_illinois_event_for_lookup(row["event"])}.get(col) for col in COLUMNS) for row in rows}
    with sqlite3.connect(DEFAULT_STANDARDS_DB_PATH) as connection:
        actual = set(connection.execute(f"SELECT {','.join(COLUMNS)} FROM time_standards WHERE source=?", (source["name"],)))
    assert actual == expected
    if name == "winter":
        assert next(row["seconds"] for row in rows if row["meet_level"] == "winter_senior_champs" and row["event"] == "100 Breast" and row["gender"] == "Female" and row["course"] == "SCY") == "68.89"
    if name == "summer":
        assert next(row["seconds"] for row in rows if row["meet_level"] == "summer_senior_champs" and row["event"] == "50 Back" and row["gender"] == "Female" and row["course"] == "SCM") == "30.53"


def test_invalid_pdf_table_row_fails_before_reference_replacement():
    with pytest.raises(ValueError, match="Invalid"):
        parse_illinois_text("LCM SCM SCY 13&14\n:31.79 50 Free :26.39", "regional", "https://example.com", "regional")
    with pytest.raises(ValueError, match="Invalid"):
        parse_illinois_senior_text("28.49 27.39 50 Freestyle 22.19 24.79 25.99", source_name="winter", source_url="https://example.com", season="winter")


@pytest.mark.parametrize("layout", [False, True])
def test_pdf_extraction_preserves_exact_national_cuts(monkeypatch, layout):
    payload = (Path(__file__).parent / "fixtures" / "standards_extraction.pdf").read_bytes()
    monkeypatch.setattr("swimresults.results.standards.importer.urlopen", lambda *args, **kwargs: BytesIO(payload))
    rows = parse_national_text(fetch_pdf_text("https://example.test/standards.pdf", layout=layout))
    assert [(row["age_group"], row["gender"], row["event"], row["course"], row["standard"], row["time"], row["seconds"]) for row in rows] == [
        ("11-12", "Female", "50 FR", "SCY", "B", "33.99", "33.99"),
        ("11-12", "Female", "50 FR", "SCY", "BB", "31.69", "31.69"),
        ("11-12", "Female", "50 FR", "SCY", "A", "29.29", "29.29"),
        ("11-12", "Female", "50 FR", "SCY", "AA", "28.09", "28.09"),
        ("11-12", "Female", "50 FR", "SCY", "AAA", "26.99", "26.99"),
        ("11-12", "Female", "50 FR", "SCY", "AAAA", "25.79", "25.79"),
        ("11-12", "Male", "50 FR", "SCY", "AAAA", "24.59", "24.59"),
        ("11-12", "Male", "50 FR", "SCY", "AAA", "25.79", "25.79"),
        ("11-12", "Male", "50 FR", "SCY", "AA", "26.99", "26.99"),
        ("11-12", "Male", "50 FR", "SCY", "A", "28.09", "28.09"),
        ("11-12", "Male", "50 FR", "SCY", "BB", "30.49", "30.49"),
        ("11-12", "Male", "50 FR", "SCY", "B", "32.79", "32.79"),
    ]
