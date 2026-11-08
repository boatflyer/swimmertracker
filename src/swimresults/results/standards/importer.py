from __future__ import annotations

import argparse
import re
import sqlite3
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Iterable
from urllib.request import Request, urlopen

from pypdf import PdfReader

NATIONAL_SOURCE = {
    "name": "usa_motivational_standards_2024_2028",
    "source_season": "2024-2028",
    "applies_from_season": 28,
    "applies_through_season": 31,
    "url": "https://www.usaswimming.org/docs/default-source/timesdocuments/time-standards/2025/2028-motivational-standards-age-group.pdf",
}

ILLINOIS_SOURCES = (
    {
        "name": "illinois_regional_standards_2026_2027",
        "source_season": "2026-2027",
        "applies_from_season": 30,
        "applies_through_season": 30,
        "meet_level": "regional",
        "url": "https://www.gomotionapp.com/ilslsc/UserFiles/File/Times/Time%20Standards/time-standards-14u---reg_040828.pdf",
    },
    {
        "name": "illinois_age_group_champs_standards_2026_2027",
        "source_season": "2026-2027",
        "applies_from_season": 30,
        "applies_through_season": 30,
        "meet_level": "age_group_champs",
        "url": "https://www.gomotionapp.com/ilslsc/UserFiles/File/Times/Time%20Standards/time-standards-14u---chmp_048952.pdf",
    },
)

ILLINOIS_SENIOR_SOURCES = (
    {
        "name": "illinois_winter_senior_standards_2026_2027",
        "source_season": "2026-2027",
        "applies_from_season": 30,
        "applies_through_season": 30,
        "season": "winter",
        "url": "https://www.gomotionapp.com/ilslsc/UserFiles/File/Times/Time%20Standards/2026-2027-senior-time-standards---winter_023135.pdf",
    },
    {
        "name": "illinois_summer_senior_standards_2026_2027",
        "source_season": "2026-2027",
        "applies_from_season": 30,
        "applies_through_season": 30,
        "season": "summer",
        "url": "https://www.gomotionapp.com/ilslsc/UserFiles/File/Times/Time%20Standards/2026-2027-senior-time-standards---summer_018394.pdf",
    },
)

COURSES = {"SCY", "SCM", "LCM"}
NATIONAL_GIRLS_STANDARDS = ("B", "BB", "A", "AA", "AAA", "AAAA")
NATIONAL_BOYS_STANDARDS = ("AAAA", "AAA", "AA", "A", "BB", "B")
TIME_TOKEN = re.compile(r"^(?:\d{1,2}:\d{2}[.,]\d{2}|:\d{2}[.,]\d{2}|\d{1,2}\.\d{2})$")
NATIONAL_GROUP_HEADER = re.compile(r"^(?P<girls>.+?) Girls Event (?P<boys>.+?) Boys$")
ILLINOIS_SECTION_HEADER = re.compile(
    r"\b(?P<section>10 and Under|11&12|13&14)\b"
)
TIME_FINDER = re.compile(r"\d{1,2}:\d{2}[.,]\d{2}|:\d{2}[.,]\d{2}|\d{1,2}\.\d{2}")

ILLINOIS_COLUMN_MAPS = {
    "10 and Under": {
        "Female": (
            ("LCM", "10"),
            ("LCM", "9&U"),
            ("SCM", "10"),
            ("SCM", "9&U"),
            ("SCY", "10"),
            ("SCY", "9&U"),
        ),
        "Male": (
            ("SCY", "9&U"),
            ("SCY", "10"),
            ("SCM", "9&U"),
            ("SCM", "10"),
            ("LCM", "9&U"),
            ("LCM", "10"),
        ),
    },
    "11&12": {
        "Female": (
            ("LCM", "12"),
            ("LCM", "11"),
            ("SCM", "12"),
            ("SCM", "11"),
            ("SCY", "12"),
            ("SCY", "11"),
        ),
        "Male": (
            ("SCY", "11"),
            ("SCY", "12"),
            ("SCM", "11"),
            ("SCM", "12"),
            ("LCM", "11"),
            ("LCM", "12"),
        ),
    },
    "13&14": {
        "Female": (
            ("LCM", "14"),
            ("LCM", "13"),
            ("SCM", "14"),
            ("SCM", "13"),
            ("SCY", "14"),
            ("SCY", "13"),
        ),
        "Male": (
            ("SCY", "13"),
            ("SCY", "14"),
            ("SCM", "13"),
            ("SCM", "14"),
            ("LCM", "13"),
            ("LCM", "14"),
        ),
    },
}

ILLINOIS_SHORT_COLUMN_MAPS = {
    "10 and Under": {
        "Female": (
            ("SCM", "10"),
            ("SCM", "9&U"),
            ("SCY", "10"),
            ("SCY", "9&U"),
        ),
        "Male": (
            ("SCY", "9&U"),
            ("SCY", "10"),
            ("SCM", "9&U"),
            ("SCM", "10"),
        ),
    },
    "11&12": {
        "Female": (
            ("SCM", "12"),
            ("SCM", "11"),
            ("SCY", "12"),
            ("SCY", "11"),
        ),
        "Male": (
            ("SCY", "11"),
            ("SCY", "12"),
            ("SCM", "11"),
            ("SCM", "12"),
        ),
    },
}

ILLINOIS_INDIVIDUAL_EVENT_PATTERNS = (
    ("1500/1650 Free", {"LCM": "1500 Free", "SCM": "1500 Free", "SCY": "1650 Free"}),
    ("800/1000 Free", {"LCM": "800 Free", "SCM": "800 Free", "SCY": "1000 Free"}),
    ("400/500 Free", {"LCM": "400 Free", "SCM": "400 Free", "SCY": "500 Free"}),
    ("200 Breast", "200 Breast"),
    ("100 Breast", "100 Breast"),
    ("50 Breast", "50 Breast"),
    ("200 Back", "200 Back"),
    ("100 Back", "100 Back"),
    ("50 Back", "50 Back"),
    ("200 Fly", "200 Fly"),
    ("100 Fly", "100 Fly"),
    ("50 Fly", "50 Fly"),
    ("200 Free", "200 Free"),
    ("100 Free", "100 Free"),
    ("100 free", "100 Free"),
    ("50 Free", "50 Free"),
    ("400 IM", "400 IM"),
    ("200 IM", "200 IM"),
    ("100 IM", "100 IM"),
)

from swimresults.shared.paths import DEFAULT_STANDARDS_DB_PATH


@dataclass(frozen=True)
class ParsedRow:
    left_values: list[str]
    middle_text: str
    right_values: list[str]


def fetch_pdf_text(url: str, *, layout: bool = False) -> str:
    request = Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urlopen(request, timeout=60) as response:
        payload = response.read()
    reader = PdfReader(BytesIO(payload))
    return "\n".join(
        (page.extract_text(extraction_mode="layout" if layout else "plain") or "")
        for page in reader.pages
    )


def normalize_time(value: str) -> str:
    value = value.replace(",", ".")
    if value.startswith(":"):
        return f"0{value}"
    return value


def time_to_seconds(value: str) -> float:
    normalized = normalize_time(value)
    if ":" in normalized:
        minutes, seconds = normalized.split(":")
        return int(minutes) * 60 + float(seconds)
    return float(normalized)


def clean_pdf_text(text: str) -> list[str]:
    text = text.replace("\xa0", " ")
    text = text.replace("\u2013", "-")
    text = text.replace(",", ".")
    text = re.sub(r"\n(SCY|SCM|LCM)\n", r" \1 ", text)
    text = re.sub(r"[ \t]+", " ", text)
    return [line.strip() for line in text.splitlines() if line.strip()]


def is_time_token(token: str) -> bool:
    return bool(TIME_TOKEN.match(token))


def split_symmetric_row(
    line: str, left_count: int, right_count: int
) -> ParsedRow | None:
    tokens = [token for token in line.replace("*", " ").split() if token]
    left_values: list[str] = []
    index = 0
    while (
        index < len(tokens)
        and len(left_values) < left_count
        and is_time_token(tokens[index])
    ):
        left_values.append(normalize_time(tokens[index]))
        index += 1

    right_values: list[str] = []
    reverse_index = len(tokens) - 1
    while (
        reverse_index >= index
        and len(right_values) < right_count
        and is_time_token(tokens[reverse_index])
    ):
        right_values.append(normalize_time(tokens[reverse_index]))
        reverse_index -= 1
    right_values.reverse()

    middle_tokens = tokens[index : reverse_index + 1]
    if (
        len(left_values) != left_count
        or len(right_values) != right_count
        or not middle_tokens
    ):
        return None

    return ParsedRow(
        left_values=left_values,
        middle_text=" ".join(middle_tokens),
        right_values=right_values,
    )


def extract_time_values(text: str) -> list[str]:
    return [normalize_time(token) for token in TIME_FINDER.findall(text)]


def match_illinois_event(
    line: str,
) -> tuple[str, str | dict[str, str], str, str] | None:
    for raw_event, normalized in ILLINOIS_INDIVIDUAL_EVENT_PATTERNS:
        index = line.lower().find(raw_event.lower())
        if index == -1:
            continue
        event_end = index + len(raw_event)
        return raw_event, normalized, line[:index], line[event_end:]
    return None


def illinois_columns_for_event(
    section: str, event_name: str, side: str
) -> tuple[tuple[str, str], ...]:
    if event_name == "100 IM":
        return ILLINOIS_SHORT_COLUMN_MAPS[section][side]
    return ILLINOIS_COLUMN_MAPS[section][side]


def illinois_event_for_course(event_name: str | dict[str, str], course: str) -> str:
    if isinstance(event_name, dict):
        return event_name[course]
    return event_name


def parse_legacy_national_text(text: str) -> list[dict]:
    rows = []
    course = None
    age_group = None
    for line in text.splitlines():
        for heading, value in (("Long Course Meters", "LCM"), ("Short Course Meters", "SCM"), ("Short Course Yards", "SCY")):
            if heading in line:
                course = value
        if "Girls" in line:
            match = re.search(r"(10\s*&\s*[Uu]nder|\d{2}(?:-\d{2}| Year Olds))\s*Girls", line)
            if match:
                age_group = "10 & under" if match[1].startswith("10") else match[1].replace(" Year Olds", "")
        matches = list(TIME_FINDER.finditer(line))
        if len(matches) != 12 or not age_group or not course:
            continue
        event = re.search(r"(\d+)\s+[MY]\s+(Free|Back|Breast|Fly|IM)\b", line[matches[-1].end():])
        if not event:
            event = re.search(r"(\d+)\s+[MY]\s+(Free|Back|Breast|Fly|IM)\b", line[matches[5].end():matches[6].start()])
        if not event:
            continue
        times = [match[0] for match in matches]
        stroke = {"Free": "FR", "Back": "BK", "Breast": "BR", "Fly": "FL", "IM": "IM"}[event[2]]
        for gender, labels, values in (("Female", NATIONAL_GIRLS_STANDARDS, times[:6]), ("Male", NATIONAL_BOYS_STANDARDS, times[6:])):
            for label, time in zip(labels, values):
                rows.append({"age_group": age_group, "gender": gender, "course": course,
                             "event": f"{event[1]} {stroke}", "standard": label,
                             "time": normalize_time(time), "seconds": time_to_seconds(time)})
    return rows


def parse_national_text(text: str) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    current_age_group: str | None = None

    for line in clean_pdf_text(text):
        if line.startswith("USA Swimming ") or line.startswith("Page "):
            continue
        if line == "B BB A AA AAA AAAA AAAA AAA AA A BB B":
            continue

        header_match = NATIONAL_GROUP_HEADER.match(line)
        if header_match:
            current_age_group = header_match.group("girls")
            continue

        if current_age_group is None:
            continue

        parsed = split_symmetric_row(line, left_count=6, right_count=6)
        if parsed is None:
            continue

        middle_tokens = parsed.middle_text.split()
        if not middle_tokens or middle_tokens[-1] not in COURSES:
            continue

        course = middle_tokens[-1]
        event = " ".join(middle_tokens[:-1])

        for standard, time in zip(NATIONAL_GIRLS_STANDARDS, parsed.left_values):
            rows.append(
                {
                    "source": NATIONAL_SOURCE["name"],
                    "source_url": NATIONAL_SOURCE["url"],
                    "source_season": NATIONAL_SOURCE["source_season"],
                    "applies_from_season": NATIONAL_SOURCE["applies_from_season"],
                    "applies_through_season": NATIONAL_SOURCE["applies_through_season"],
                    "age_group": current_age_group,
                    "gender": "Female",
                    "event": event,
                    "course": course,
                    "standard": standard,
                    "time": time,
                    "seconds": f"{time_to_seconds(time):.2f}",
                }
            )

        for standard, time in zip(NATIONAL_BOYS_STANDARDS, parsed.right_values):
            rows.append(
                {
                    "source": NATIONAL_SOURCE["name"],
                    "source_url": NATIONAL_SOURCE["url"],
                    "source_season": NATIONAL_SOURCE["source_season"],
                    "applies_from_season": NATIONAL_SOURCE["applies_from_season"],
                    "applies_through_season": NATIONAL_SOURCE["applies_through_season"],
                    "age_group": current_age_group,
                    "gender": "Male",
                    "event": event,
                    "course": course,
                    "standard": standard,
                    "time": time,
                    "seconds": f"{time_to_seconds(time):.2f}",
                }
            )

    return rows


def parse_illinois_text(
    text: str,
    source_name: str,
    source_url: str,
    meet_level: str,
    source_season: str = "",
    applies_from_season: int | None = None,
    applies_through_season: int | None = None,
) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    current_section: str | None = None

    for line in clean_pdf_text(text):
        header_match = ILLINOIS_SECTION_HEADER.search(line)
        if header_match:
            current_section = header_match.group("section")
            continue

        if line.startswith("GIRLS BOYS"):
            continue

        if current_section is None or "Relay" in line:
            continue

        matched = match_illinois_event(line)
        if matched is None:
            continue
        _, normalized_event, left_text, right_text = matched
        left_values = extract_time_values(left_text)
        right_values = extract_time_values(right_text)

        female_columns = illinois_columns_for_event(
            current_section,
            normalized_event if isinstance(normalized_event, str) else "",
            "Female",
        )
        male_columns = illinois_columns_for_event(
            current_section,
            normalized_event if isinstance(normalized_event, str) else "",
            "Male",
        )
        if len(left_values) != len(female_columns) or len(right_values) != len(
            male_columns
        ):
            raise ValueError(f"Invalid {source_name} row: {line}")

        for (course, age_group), time in zip(female_columns, left_values):
            rows.append(
                {
                    "source": source_name,
                    "source_url": source_url,
                    "source_season": source_season,
                    "applies_from_season": applies_from_season,
                    "applies_through_season": applies_through_season,
                    "meet_level": meet_level,
                    "gender": "Female",
                    "section": current_section,
                    "age_group": age_group,
                    "event": illinois_event_for_course(normalized_event, course),
                    "course": course,
                    "time": time,
                    "seconds": f"{time_to_seconds(time):.2f}",
                }
            )

        for (course, age_group), time in zip(male_columns, right_values):
            rows.append(
                {
                    "source": source_name,
                    "source_url": source_url,
                    "source_season": source_season,
                    "applies_from_season": applies_from_season,
                    "applies_through_season": applies_through_season,
                    "meet_level": meet_level,
                    "gender": "Male",
                    "section": current_section,
                    "age_group": age_group,
                    "event": illinois_event_for_course(normalized_event, course),
                    "course": course,
                    "time": time,
                    "seconds": f"{time_to_seconds(time):.2f}",
                }
            )

    return rows


def normalize_senior_event(event: str, course: str) -> str | None:
    text = " ".join((event or "").replace("ﬂ", "fl").split())
    if "Relay" in text:
        return None
    replacements = {
        "Freestyle": "Free",
        "Backstroke": "Back",
        "Breaststroke": "Breast",
        "Breastroke": "Breast",
        "Butterfly": "Fly",
        "Individual Medley": "IM",
    }
    for source, target in replacements.items():
        text = text.replace(source, target)
    if text.startswith("400/500 Free"):
        return "500 Free" if course == "SCY" else "400 Free"
    if text.startswith("800/1000 Free"):
        return "1000 Free" if course == "SCY" else "800 Free"
    if text.startswith("1500/1650 Free"):
        return "1650 Free" if course == "SCY" else "1500 Free"
    return text


def parse_illinois_senior_text(
    text: str,
    *,
    source_name: str,
    source_url: str,
    season: str,
    source_season: str = "",
    applies_from_season: int | None = None,
    applies_through_season: int | None = None,
) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    level = "champs"
    for line in clean_pdf_text(text):
        if "REGIONAL CHAMPIONSHIPS" in line:
            level = "regional"
            continue
        if "Relay" in line:
            continue
        parsed = split_symmetric_row(line, left_count=3, right_count=3)
        if parsed is None:
            if re.search(
                r"\b(?:Freestyle|Backstroke|Breaststroke|Breastroke|Butterfly|Individual Medley)\b",
                line,
            ):
                raise ValueError(f"Invalid {source_name} row: {line}")
            continue
        for gender, courses, times in (
            ("Female", ("LCM", "SCM", "SCY"), parsed.left_values),
            ("Male", ("SCY", "SCM", "LCM"), parsed.right_values),
        ):
            for course, time in zip(courses, times):
                event = normalize_senior_event(parsed.middle_text, course)
                rows.append(
                    {
                        "source": source_name,
                        "source_url": source_url,
                        "source_season": source_season,
                        "applies_from_season": applies_from_season,
                        "applies_through_season": applies_through_season,
                        "meet_level": f"{season}_senior_{level}",
                        "gender": gender,
                        "section": f"{season.title()} Senior"
                        + (" Regional" if level == "regional" else ""),
                        "age_group": "15-18",
                        "event": event,
                        "course": course,
                        "time": time,
                        "seconds": f"{time_to_seconds(time):.2f}",
                    }
                )
    if {row["meet_level"] for row in rows} != {
        f"{season}_senior_champs",
        f"{season}_senior_regional",
    }:
        raise ValueError(f"Could not parse both {season} Illinois senior sections.")
    return rows


def normalize_illinois_event_for_lookup(event: str) -> str:
    text = " ".join((event or "").replace("-", " ").split()).title()
    if not text:
        return ""
    try:
        distance_text, stroke_text = text.split(" ", 1)
        distance = int(distance_text)
    except ValueError:
        return text
    stroke = {
        "Free": "FR",
        "Back": "BK",
        "Breast": "BR",
        "Fly": "FL",
        "Im": "IM",
    }.get(stroke_text)
    if stroke is None:
        return text
    return f"{distance} {stroke}"


def connect_standards_db(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(db_path)
    connection.row_factory = sqlite3.Row
    return connection


def init_standards_db(connection: sqlite3.Connection) -> None:
    from swimresults.results.standards.repository import create_schema

    create_schema(connection)
    connection.commit()


def write_standards_sqlite(
    db_path: Path,
    national_rows: Iterable[dict[str, str]],
    illinois_rows: Iterable[dict[str, str]],
) -> Path:
    from swimresults.results.standards.repository import insert_rows

    national, illinois = list(national_rows), list(illinois_rows)
    if not national or not illinois:
        raise ValueError(
            "Both national and Illinois rows are required to write standards SQLite data."
        )
    connection = connect_standards_db(db_path)
    try:
        init_standards_db(connection)
        connection.execute("DELETE FROM time_standards")
        rows = [
            {**r, "family": "national", "source_season": r.get("source_season", "")}
            for r in national
        ]
        rows += [
            {
                **r,
                "family": "illinois",
                "source_season": r.get("source_season", ""),
                "event": normalize_illinois_event_for_lookup(r["event"]),
            }
            for r in illinois
        ]
        insert_rows(connection, rows)
        connection.execute("DROP TABLE IF EXISTS national_standards")
        connection.execute("DROP TABLE IF EXISTS illinois_standards")
        connection.commit()
    finally:
        connection.close()
    return db_path


def export_standards(output_dir: Path) -> Path:
    national_rows = parse_national_text(fetch_pdf_text(NATIONAL_SOURCE["url"]))

    illinois_rows: list[dict[str, str]] = []
    for source in ILLINOIS_SOURCES:
        illinois_rows.extend(
            parse_illinois_text(
                fetch_pdf_text(source["url"], layout=True),
                source_name=source["name"],
                source_url=source["url"],
                meet_level=source["meet_level"],
                source_season=source["source_season"],
                applies_from_season=source["applies_from_season"],
                applies_through_season=source["applies_through_season"],
            )
        )

    for source in ILLINOIS_SENIOR_SOURCES:
        illinois_rows.extend(
            parse_illinois_senior_text(
                fetch_pdf_text(source["url"], layout=True),
                source_name=source["name"],
                source_url=source["url"],
                season=source["season"],
                source_season=source["source_season"],
                applies_from_season=source["applies_from_season"],
                applies_through_season=source["applies_through_season"],
            )
        )

    return write_standards_sqlite(
        output_dir / "standards.sqlite", national_rows, illinois_rows
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Export national and Illinois swim standards to a single SQLite file."
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_STANDARDS_DB_PATH.parent,
        help="Directory where standards.sqlite will be written.",
    )
    args = parser.parse_args()

    standards_db = export_standards(args.output_dir)
    print(f"Wrote {standards_db}")


if __name__ == "__main__":
    main()
