import csv
import sqlite3
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from tests._test_data import init_db as init_results_db
from swimresults.imports.models import ParsedMeet, ParsedResult
from swimresults.imports.service import export_csv, import_source_paths
from swimresults.imports.formats.hy3 import parse_d1_line, parse_hy3_file_full, parse_hy3_stream
from swimresults.imports.repository import replace_source_swimmers, write_meet_results


def init_full_db(connection: sqlite3.Connection) -> None:
    init_results_db(connection)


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


def build_d1_line_new_usas_hex_layout(
    *,
    gender: str = "F",
    source_member_number: str = "12345",
    last_name: str = "Doe",
    first_name: str = "Jane",
    preferred_name: str = "Janie",
    middle_initial: str = "Q",
    usaswimming_id: str = "AD68659C1FEE45",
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
    chars[69:83] = list(usaswimming_id[:14].ljust(14))
    chars[87:95] = list(dob[:8].ljust(8))
    return "".join(chars)


def build_b1_line(
    *,
    name: str = "Course Test Meet",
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


def build_e1_line(
    *,
    member_number: str,
    distance: int = 100,
    stroke: str = "A",
    low_age: int = 11,
    high_age: int = 12,
    gender: str = "F",
) -> str:
    chars = [" "] * 130
    chars[0:2] = list("E1")
    chars[2:3] = list(gender[:1])
    chars[3:8] = list(member_number[:5].ljust(5))
    chars[15:21] = list(str(distance).rjust(6))
    chars[21:22] = list(stroke[:1])
    chars[23:25] = list(str(low_age).rjust(2))
    chars[25:28] = list(str(high_age).rjust(3))
    return "".join(chars)


def build_e2_line(*, course: str, time_seconds: float = 60.0, round_letter: str = "F") -> str:
    chars = [" "] * 130
    chars[0:2] = list("E2")
    chars[2:3] = list(round_letter[:1])
    chars[3:11] = list(f"{time_seconds:.2f}".rjust(8))
    chars[11:12] = list(course[:1])
    return "".join(chars)


def build_h1_line() -> str:
    return "H1" + (" " * 128)


class Hy3ImportTests(unittest.TestCase):
    def test_h1_marks_only_the_active_individual_result_disqualified(self) -> None:
        with TemporaryDirectory() as directory:
            path = Path(directory) / "dq.hy3"
            path.write_text(
                "\n".join(
                    [
                        build_b1_line(),
                        build_c1_line(),
                        build_d1_line(),
                        build_e1_line(member_number="12345", distance=50),
                        build_e2_line(course="Y", time_seconds=29.51),
                        "G1" + (" " * 128),
                        build_h1_line(),
                        build_e1_line(member_number="12345", distance=100),
                        build_e2_line(course="Y", time_seconds=61.25),
                        "F2" + (" " * 128),
                        build_h1_line(),
                    ]
                ),
                encoding="latin-1",
            )
            _swimmers, _meet, results = parse_hy3_file_full(path)

        self.assertEqual([result.flags for result in results], [("DQ",), ()])

    def test_disqualified_result_is_stored_with_participation(self) -> None:
        with TemporaryDirectory() as directory:
            connection = sqlite3.connect(Path(directory) / "results.sqlite")
            init_full_db(connection)
            connection.execute(
                """INSERT INTO swimmers (
                    swimmer_id, name, gender, hometown, swimmer_age, roster_page,
                    roster_url, swimmer_url, last_seen_at, last_synced_at, last_error
                ) VALUES (1, 'Jane Doe', 'F', NULL, 14, 0, '', '', '', NULL, NULL)"""
            )
            result = ParsedResult(
                member_number="12345",
                team_code="FMC",
                distance=50,
                stroke_letter="A",
                course="Y",
                round_letter="F",
                time_seconds=29.51,
                swimmer_age=14,
                flags=("DQ",),
            )
            write_meet_results(
                connection,
                source_file="/uploads/dq.hy3",
                meet=ParsedMeet("DQ Meet", "Pool", "2026-02-01", "2026-02-01"),
                swimmer_ids_by_member={("FMC", "12345"): 1},
                parsed_results=[result],
            )
            stored = connection.execute("SELECT flags FROM results").fetchone()
            participated = connection.execute("SELECT COUNT(*) FROM swimmer_meets").fetchone()[0]
            connection.close()

        self.assertEqual(stored[0], "DQ")
        self.assertEqual(participated, 1)

    def test_logically_identical_cross_format_result_is_replaced(self) -> None:
        with TemporaryDirectory() as directory:
            connection = sqlite3.connect(Path(directory) / "results.sqlite")
            init_full_db(connection)
            connection.execute(
                """
                INSERT INTO swimmers (
                    swimmer_id, name, gender, hometown, swimmer_age, roster_page,
                    roster_url, swimmer_url, last_seen_at, last_synced_at, last_error
                ) VALUES (1, 'Jane Doe', 'F', NULL, 14, 0, '', '', '', NULL, NULL)
                """
            )
            meet = ParsedMeet(
                name="Cross-format Meet",
                venue="Test Pool",
                start_date="2026-03-14",
                end_date="2026-03-14",
                canonical_course="Y",
            )
            result = ParsedResult(
                member_number="12345",
                team_code="FMC",
                distance=100,
                stroke_letter="A",
                course="Y",
                round_letter="F",
                time_seconds=60.25,
                swimmer_age=14,
            )
            member_map = {("FMC", "12345"): 1}

            write_meet_results(
                connection,
                source_file="/uploads/meet.hy3",
                meet=meet,
                swimmer_ids_by_member=member_map,
                parsed_results=[result],
            )
            write_meet_results(
                connection,
                source_file="/uploads/meet.mdb",
                meet=meet,
                swimmer_ids_by_member=member_map,
                parsed_results=[result],
                source_kind="meet_manager",
            )

            rows = connection.execute("SELECT source_url, result_url FROM results").fetchall()
            connection.close()

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][0], "/uploads/meet.mdb")
        self.assertTrue(rows[0][1].startswith("meet_manager://1/"))
        self.assertTrue(rows[0][1].endswith("/1|100|Y|1/Finals"))

    def test_parse_d1_line_returns_swimmer(self) -> None:
        swimmer = parse_d1_line(
            build_d1_line(),
            source_file="/tmp/sample.hy3",
            line_number=7,
            team_code="FMC",
        )
        assert swimmer is not None
        self.assertEqual(swimmer.source_file, "/tmp/sample.hy3")
        self.assertEqual(swimmer.line_number, 7)
        self.assertEqual(swimmer.last_name, "Doe")
        self.assertEqual(swimmer.first_name, "Jane")
        self.assertEqual(swimmer.age, 14)
        self.assertEqual(swimmer.dob, "2011-05-09")
        self.assertEqual(swimmer.team_code, "FMC")
        self.assertEqual(swimmer.usaswimming_id, "ABCDEF12345678")
        self.assertEqual(swimmer.source_member_number, "12345")

    def test_parse_hy3_stream_tracks_team_code_from_c1(self) -> None:
        contents = "\n".join(
            [
                "A0HEADER",
                build_c1_line("FMC"),
                build_d1_line(last_name="Doe", first_name="Jane"),
                build_c1_line("OUT"),
                build_d1_line(last_name="Outsider", first_name="Sam", gender="M", age="15"),
            ]
        )
        swimmers = parse_hy3_stream(contents.splitlines(keepends=True), source_file="/tmp/sample.hy3")
        self.assertEqual(len(swimmers), 2)
        self.assertEqual(swimmers[0].last_name, "Doe")
        self.assertEqual(swimmers[0].team_code, "FMC")
        self.assertEqual(swimmers[1].last_name, "Outsider")
        self.assertEqual(swimmers[1].team_code, "OUT")

    def test_parse_d1_line_supports_new_hex_usas_layout(self) -> None:
        swimmer = parse_d1_line(
            build_d1_line_new_usas_hex_layout(),
            source_file="/tmp/sample.hy3",
            line_number=8,
            team_code="FMC",
        )
        assert swimmer is not None
        self.assertEqual(swimmer.usaswimming_id, "AD68659C1FEE45")

    def test_replace_source_swimmers_replaces_existing_rows(self) -> None:
        connection = sqlite3.connect(":memory:")
        connection.row_factory = sqlite3.Row
        init_full_db(connection)

        first_batch = parse_hy3_stream(
            [build_c1_line("FMC") + "\n", build_d1_line(last_name="Doe", first_name="Jane")],
            source_file="/tmp/sample.hy3",
        )
        second_batch = parse_hy3_stream(
            [
                build_c1_line("FMC") + "\n",
                build_d1_line(
                    last_name="Smith",
                    first_name="John",
                    gender="M",
                    preferred_name="John",
                    usaswimming_id="ZYXWVU87654321",
                ),
            ],
            source_file="/tmp/sample.hy3",
        )

        replace_source_swimmers(
            connection,
            source_file="/tmp/sample.hy3",
            swimmers=first_batch,
            imported_at="2026-04-10T22:00:00+00:00",
        )
        replace_source_swimmers(
            connection,
            source_file="/tmp/sample.hy3",
            swimmers=second_batch,
            imported_at="2026-04-10T22:15:00+00:00",
        )

        rows = connection.execute("SELECT last_name FROM identity_evidence").fetchall()
        self.assertEqual([row["last_name"] for row in rows], ["Smith"])
        member_rows = connection.execute("SELECT last_name FROM import_identities").fetchall()
        self.assertEqual([row["last_name"] for row in member_rows], ["Smith"])

    def test_export_csv_writes_selected_source_rows(self) -> None:
        connection = sqlite3.connect(":memory:")
        connection.row_factory = sqlite3.Row
        init_full_db(connection)

        first_source = parse_hy3_stream(
            [build_c1_line("FMC") + "\n", build_d1_line(last_name="Doe", first_name="Jane")],
            source_file="/tmp/first.hy3",
        )
        second_source = parse_hy3_stream(
            [
                build_c1_line("FMC") + "\n",
                build_d1_line(
                    last_name="Smith",
                    first_name="John",
                    gender="M",
                    preferred_name="John",
                    usaswimming_id="ZYXWVU87654321",
                ),
            ],
            source_file="/tmp/second.hy3",
        )

        replace_source_swimmers(
            connection,
            source_file="/tmp/first.hy3",
            swimmers=first_source,
            imported_at="2026-04-10T22:00:00+00:00",
        )
        replace_source_swimmers(
            connection,
            source_file="/tmp/second.hy3",
            swimmers=second_source,
            imported_at="2026-04-10T22:00:00+00:00",
        )

        with TemporaryDirectory() as temp_dir:
            output_path = Path(temp_dir) / "hy3.csv"
            count = export_csv(connection, output_path, source_files=["/tmp/second.hy3"])
            self.assertEqual(count, 1)

            with output_path.open("r", encoding="utf-8", newline="") as handle:
                rows = list(csv.DictReader(handle))

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["source_file"], "/tmp/second.hy3")
        self.assertEqual(rows[0]["last_name"], "Smith")
        self.assertEqual(rows[0]["usaswimming_id"], "ZYXWVU87654321")

    def test_import_source_paths_returns_import_counts(self) -> None:
        connection = sqlite3.connect(":memory:")
        connection.row_factory = sqlite3.Row
        init_full_db(connection)

        with TemporaryDirectory() as temp_dir:
            input_path = Path(temp_dir) / "sample.hy3"
            input_path.write_text(
                build_c1_line("FMC") + "\n" + build_d1_line(last_name="Doe", first_name="Jane"),
                encoding="latin-1",
            )
            results = import_source_paths(connection, [input_path], imported_at="2026-04-10T22:00:00+00:00")

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["input_path"], str(input_path))
        self.assertEqual(results[0]["imported_count"], 1)

    def test_result_courses_are_canonical_and_mixed_meet_course_is_undecided(self) -> None:
        connection = sqlite3.connect(":memory:")
        connection.row_factory = sqlite3.Row
        init_full_db(connection)

        lines = [build_b1_line(), build_c1_line("FMC")]
        for index, course in enumerate(("Y", "S", "M", "L"), start=1):
            member_number = f"{index:05d}"
            lines.extend(
                [
                    build_d1_line(
                        source_member_number=member_number,
                        last_name=f"Course{index}",
                        first_name="Swimmer",
                        preferred_name="",
                        usaswimming_id=f"COURSE{index:08d}",
                    ),
                    build_e1_line(member_number=member_number, distance=50 * index),
                    build_e2_line(course=course, time_seconds=25.0 + index),
                ]
            )

        with TemporaryDirectory() as temp_dir:
            input_path = Path(temp_dir) / "courses.hy3"
            input_path.write_text("\n".join(lines), encoding="latin-1")
            _swimmers, meet, parsed_results = parse_hy3_file_full(input_path)
            imported = import_source_paths(
                connection,
                [input_path],
                imported_at="2026-09-06T20:00:00+00:00",
            )[0]

        self.assertIsNotNone(meet)
        assert meet is not None
        self.assertIsNone(meet.canonical_course)
        self.assertEqual([result.course for result in parsed_results], ["Y", "S", "S", "L"])
        self.assertEqual({result.event_age for result in parsed_results}, {"11-12"})
        self.assertEqual(imported["results_written"], 4)
        stored = connection.execute(
            "SELECT event_course, event_id, event_age FROM results ORDER BY event_distance"
        ).fetchall()
        self.assertEqual(
            [(row["event_course"], row["event_id"]) for row in stored],
            [("Y", "1|50|Y|1"), ("S", "1|100|S|1"), ("S", "1|150|S|1"), ("L", "1|200|L|1")],
        )
        self.assertEqual({row["event_age"] for row in stored}, {"11-12"})
        eligibility = connection.execute(
            "SELECT gender, low_age, high_age FROM imported_meet_event_eligibility"
        ).fetchall()
        self.assertEqual([tuple(row) for row in eligibility], [("F", 11, 12)])

    def test_single_result_course_is_added_to_meet_info(self) -> None:
        with TemporaryDirectory() as temp_dir:
            input_path = Path(temp_dir) / "single-course.hy3"
            input_path.write_text(
                "\n".join(
                    (
                        build_b1_line(),
                        build_c1_line("FMC"),
                        build_d1_line(),
                        build_e1_line(member_number="12345"),
                        build_e2_line(course="M"),
                    )
                ),
                encoding="latin-1",
            )
            _swimmers, meet, results = parse_hy3_file_full(input_path)

        self.assertEqual([result.course for result in results], ["S"])
        self.assertIsNotNone(meet)
        assert meet is not None
        self.assertEqual(meet.canonical_course, "S")

    def test_meet_import_uses_date_based_course_season_without_changing_pool_course(self) -> None:
        connection = sqlite3.connect(":memory:")
        connection.row_factory = sqlite3.Row
        init_full_db(connection)
        connection.execute(
            """
            INSERT INTO team_rosters (
                name, roster_kind, season_id, course_type, owner_only,
                created_at, created_by, updated_at, updated_by
            ) VALUES ('2026-2027 Short Course', 'seasonal', 30, 'short', 0,
                      'now', 'test', 'now', 'test')
            """
        )
        connection.commit()
        lines = [
            build_b1_line(start_date="06152025", end_date="06152025"),
            build_c1_line("FMC"),
            build_d1_line(
                source_member_number="12345",
                last_name="Eligible",
                first_name="Long",
                preferred_name="",
                age="17",
                usaswimming_id="LONG0012345678",
            ),
            build_e1_line(member_number="12345"),
            build_e2_line(course="Y", time_seconds=60.0),
            build_d1_line(
                source_member_number="54321",
                last_name="Aged",
                first_name="Out",
                preferred_name="",
                age="19",
                usaswimming_id="AGED0012345678",
            ),
            build_e1_line(member_number="54321"),
            build_e2_line(course="Y", time_seconds=61.0),
        ]

        with TemporaryDirectory() as temp_dir:
            input_path = Path(temp_dir) / "past-long.hy3"
            input_path.write_text("\n".join(lines), encoding="latin-1")
            imported = import_source_paths(connection, [input_path])[0]

        long_roster = connection.execute(
            """
            SELECT team_roster_id, name FROM team_rosters
            WHERE season_id = 28 AND course_type = 'long'
            """
        ).fetchone()
        self.assertEqual(long_roster["name"], "2024-2025 Long Course")
        long_members = connection.execute(
            "SELECT swimmer_id FROM team_roster_members WHERE team_roster_id = ?",
            (long_roster["team_roster_id"],),
        ).fetchall()
        current_members = connection.execute(
            """
            SELECT member.swimmer_id
            FROM team_roster_members member
            JOIN team_rosters roster USING(team_roster_id)
            WHERE roster.season_id = 30 AND roster.course_type = 'short'
            """
        ).fetchall()
        self.assertEqual(imported["roster_members_added"], {"long": 2})
        self.assertEqual(
            {row[0] for row in connection.execute("SELECT DISTINCT event_course FROM results").fetchall()},
            {"Y"},
        )
        self.assertEqual(len(long_members), 2)
        self.assertEqual(current_members, [])

    def test_result_member_numbers_are_scoped_to_the_source_team(self) -> None:
        connection = sqlite3.connect(":memory:")
        connection.row_factory = sqlite3.Row
        init_full_db(connection)
        lines = [
            build_b1_line(name="Duplicate Member Numbers"),
            build_c1_line("FMC"),
            build_d1_line(
                source_member_number="12345",
                last_name="Club",
                first_name="One",
                preferred_name="",
                usaswimming_id="CLUB0012345678",
            ),
            build_e1_line(member_number="12345"),
            build_e2_line(course="Y", time_seconds=60.0),
            build_c1_line("UN-0"),
            build_d1_line(
                source_member_number="12345",
                last_name="Unaffiliated",
                first_name="Two",
                preferred_name="",
                usaswimming_id="UNAF0012345678",
            ),
            build_e1_line(member_number="12345"),
            build_e2_line(course="Y", time_seconds=61.0),
        ]

        with TemporaryDirectory() as temp_dir:
            input_path = Path(temp_dir) / "duplicate-member-numbers.hy3"
            input_path.write_text("\n".join(lines), encoding="latin-1")
            imported = import_source_paths(
                connection,
                [input_path],
                allowed_team_codes={"FMC", "UN0"},
            )[0]

        stored = connection.execute(
            """
            SELECT s.name, r.time_seconds
            FROM results r
            JOIN swimmers s ON s.swimmer_id = r.swimmer_id
            ORDER BY r.time_seconds
            """
        ).fetchall()
        self.assertEqual(imported["results_written"], 2)
        self.assertEqual(
            [(row["name"], row["time_seconds"]) for row in stored],
            [("One Club", 60.0), ("Two Unaffiliated", 61.0)],
        )

    def test_same_usaswimming_id_merges_to_one_member(self) -> None:
        connection = sqlite3.connect(":memory:")
        connection.row_factory = sqlite3.Row
        init_full_db(connection)

        first_source = parse_hy3_stream(
            [
                build_c1_line("FMC") + "\n",
                build_d1_line(last_name="Doe", first_name="Jane", source_member_number="11111"),
            ],
            source_file="/tmp/first.hy3",
        )
        second_source = parse_hy3_stream(
            [
                build_c1_line("FMC") + "\n",
                build_d1_line(last_name="Doe", first_name="Jane", source_member_number="22222"),
            ],
            source_file="/tmp/second.hy3",
        )

        replace_source_swimmers(
            connection,
            source_file="/tmp/first.hy3",
            swimmers=first_source,
            imported_at="2026-04-10T22:00:00+00:00",
        )
        replace_source_swimmers(
            connection,
            source_file="/tmp/second.hy3",
            swimmers=second_source,
            imported_at="2026-04-10T22:05:00+00:00",
        )

        member_count = connection.execute("SELECT COUNT(*) FROM import_identities").fetchone()[0]
        record_count = connection.execute("SELECT COUNT(*) FROM identity_evidence").fetchone()[0]
        self.assertEqual(member_count, 1)
        self.assertEqual(record_count, 2)

    def test_non_fmc_swimmer_is_filtered_out(self) -> None:
        connection = sqlite3.connect(":memory:")
        connection.row_factory = sqlite3.Row
        init_full_db(connection)

        swimmers = parse_hy3_stream(
            [
                build_c1_line("OUT") + "\n",
                build_d1_line(last_name="Outside", first_name="Taylor", preferred_name="Taylor"),
            ],
            source_file="/tmp/sample.hy3",
        )
        imported_count = replace_source_swimmers(
            connection,
            source_file="/tmp/sample.hy3",
            swimmers=swimmers,
            imported_at="2026-04-10T22:00:00+00:00",
        )

        self.assertEqual(imported_count, 0)
        self.assertEqual(connection.execute("SELECT COUNT(*) FROM import_identities").fetchone()[0], 0)

    def test_swimmer_without_usaswimming_id_is_filtered_out(self) -> None:
        connection = sqlite3.connect(":memory:")
        connection.row_factory = sqlite3.Row
        init_full_db(connection)

        swimmers = parse_hy3_stream(
            [
                build_c1_line("FMC") + "\n",
                build_d1_line(last_name="Noid", first_name="Ima", usaswimming_id=""),
            ],
            source_file="/tmp/sample.hy3",
        )
        imported_count = replace_source_swimmers(
            connection,
            source_file="/tmp/sample.hy3",
            swimmers=swimmers,
            imported_at="2026-04-10T22:00:00+00:00",
        )

        self.assertEqual(imported_count, 0)
        self.assertEqual(connection.execute("SELECT COUNT(*) FROM swimmers").fetchone()[0], 0)

    def test_import_creates_swimmer_profile_keyed_by_usaswimming_id(self) -> None:
        connection = sqlite3.connect(":memory:")
        connection.row_factory = sqlite3.Row
        init_full_db(connection)

        swimmers = parse_hy3_stream(
            [
                build_c1_line("FMC") + "\n",
                build_d1_line(last_name="Doe", first_name="Jane", preferred_name="Janie"),
            ],
            source_file="/tmp/sample.hy3",
        )
        replace_source_swimmers(
            connection,
            source_file="/tmp/sample.hy3",
            swimmers=swimmers,
            imported_at="2026-04-10T22:00:00+00:00",
        )

        rows = connection.execute(
            "SELECT swimmer_id, name, gender, swimmer_age, usaswimming_id, last_error FROM swimmers"
        ).fetchall()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["name"], "Janie Doe")
        self.assertEqual(rows[0]["gender"], "F")
        self.assertEqual(rows[0]["swimmer_age"], 14)
        self.assertEqual(rows[0]["usaswimming_id"], "ABCDEF12345678")
        self.assertIsNone(rows[0]["last_error"])

        member = connection.execute(
            "SELECT club_swimmer_id, usaswimming_id FROM import_identities"
        ).fetchone()
        self.assertEqual(member["club_swimmer_id"], rows[0]["swimmer_id"])
        self.assertEqual(member["usaswimming_id"], "ABCDEF12345678")

    def test_reimport_updates_existing_swimmer_profile(self) -> None:
        connection = sqlite3.connect(":memory:")
        connection.row_factory = sqlite3.Row
        init_full_db(connection)

        first = parse_hy3_stream(
            [build_c1_line("FMC") + "\n", build_d1_line(age="14")],
            source_file="/tmp/first.hy3",
        )
        replace_source_swimmers(
            connection,
            source_file="/tmp/first.hy3",
            swimmers=first,
            imported_at="2026-04-10T22:00:00+00:00",
        )

        second = parse_hy3_stream(
            [build_c1_line("FMC") + "\n", build_d1_line(age="15")],
            source_file="/tmp/second.hy3",
        )
        replace_source_swimmers(
            connection,
            source_file="/tmp/second.hy3",
            swimmers=second,
            imported_at="2026-04-11T22:00:00+00:00",
        )

        rows = connection.execute(
            "SELECT swimmer_id, swimmer_age FROM swimmers"
        ).fetchall()
        self.assertEqual(len(rows), 1, "usaswimming_id should be unique across reimports")
        self.assertEqual(rows[0]["swimmer_age"], 15)

if __name__ == "__main__":
    unittest.main()
