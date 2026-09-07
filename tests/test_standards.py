import unittest

from swimresults.results.standards.importer import parse_illinois_senior_text, parse_illinois_text, parse_national_text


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
        53.39 59.29 1:01.59 48.49 53.89 56.09
        50 Freestyle
        59.09 1:05.49 1:08.19 54.19 1:00.19 1:02.69
        50 Freestyle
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


if __name__ == "__main__":
    unittest.main()
