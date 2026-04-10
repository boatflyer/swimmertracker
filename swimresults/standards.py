from __future__ import annotations

import argparse
import csv
import re
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Iterable
from urllib.request import Request, urlopen

from pypdf import PdfReader

NATIONAL_SOURCE = {
    "name": "usa_motivational_standards_2024_2028",
    "url": "https://www.usaswimming.org/docs/default-source/timesdocuments/time-standards/2025/2028-motivational-standards-age-group.pdf",
}

ILLINOIS_SOURCES = (
    {
        "name": "illinois_regional_standards_2025_2026",
        "meet_level": "regional",
        "url": "https://www.gomotionapp.com/ilslsc/UserFiles/Image/QuickUpload/time-standards-25-26-regional_035896.pdf",
    },
    {
        "name": "illinois_age_group_champs_standards_2025_2026",
        "meet_level": "age_group_champs",
        "url": "https://www.gomotionapp.com/ilslsc/UserFiles/Image/QuickUpload/time-standards-25-26-age-group-champs_027998.pdf",
    },
)

COURSES = {"SCY", "SCM", "LCM"}
NATIONAL_GIRLS_STANDARDS = ("B", "BB", "A", "AA", "AAA", "AAAA")
NATIONAL_BOYS_STANDARDS = ("AAAA", "AAA", "AA", "A", "BB", "B")
TIME_TOKEN = re.compile(r"^(?:\d{1,2}:\d{2}[.,]\d{2}|:\d{2}[.,]\d{2}|\d{1,2}\.\d{2})$")
NATIONAL_GROUP_HEADER = re.compile(r"^(?P<girls>.+?) Girls Event (?P<boys>.+?) Boys$")
ILLINOIS_SECTION_HEADER = re.compile(r"LCM SCM SCY (?P<section>10 and Under|11&12|13&14)\b")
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


@dataclass(frozen=True)
class ParsedRow:
    left_values: list[str]
    middle_text: str
    right_values: list[str]


def fetch_pdf_text(url: str) -> str:
    request = Request(url, headers={"User-Agent": "Mozilla/5.0"})
    payload = urlopen(request).read()
    reader = PdfReader(BytesIO(payload))
    return "\n".join((page.extract_text() or "") for page in reader.pages)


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


def split_symmetric_row(line: str, left_count: int, right_count: int) -> ParsedRow | None:
    tokens = [token for token in line.replace("*", " ").split() if token]
    left_values: list[str] = []
    index = 0
    while index < len(tokens) and len(left_values) < left_count and is_time_token(tokens[index]):
        left_values.append(normalize_time(tokens[index]))
        index += 1

    right_values: list[str] = []
    reverse_index = len(tokens) - 1
    while reverse_index >= index and len(right_values) < right_count and is_time_token(tokens[reverse_index]):
        right_values.append(normalize_time(tokens[reverse_index]))
        reverse_index -= 1
    right_values.reverse()

    middle_tokens = tokens[index : reverse_index + 1]
    if len(left_values) != left_count or len(right_values) != right_count or not middle_tokens:
        return None

    return ParsedRow(left_values=left_values, middle_text=" ".join(middle_tokens), right_values=right_values)


def extract_time_values(text: str) -> list[str]:
    return [normalize_time(token) for token in TIME_FINDER.findall(text)]


def match_illinois_event(line: str) -> tuple[str, str | dict[str, str], str, str] | None:
    for raw_event, normalized in ILLINOIS_INDIVIDUAL_EVENT_PATTERNS:
        index = line.lower().find(raw_event.lower())
        if index == -1:
            continue
        event_end = index + len(raw_event)
        return raw_event, normalized, line[:index], line[event_end:]
    return None


def illinois_columns_for_event(section: str, event_name: str, side: str) -> tuple[tuple[str, str], ...]:
    if event_name == "100 IM":
        return ILLINOIS_SHORT_COLUMN_MAPS[section][side]
    return ILLINOIS_COLUMN_MAPS[section][side]


def illinois_event_for_course(event_name: str | dict[str, str], course: str) -> str:
    if isinstance(event_name, dict):
        return event_name[course]
    return event_name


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


def parse_illinois_text(text: str, source_name: str, source_url: str, meet_level: str) -> list[dict[str, str]]:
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

        female_columns = illinois_columns_for_event(current_section, normalized_event if isinstance(normalized_event, str) else "", "Female")
        male_columns = illinois_columns_for_event(current_section, normalized_event if isinstance(normalized_event, str) else "", "Male")
        if len(left_values) != len(female_columns) or len(right_values) != len(male_columns):
            continue

        for (course, age_group), time in zip(female_columns, left_values):
            rows.append(
                {
                    "source": source_name,
                    "source_url": source_url,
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


def write_csv(path: Path, rows: Iterable[dict[str, str]]) -> None:
    rows = list(rows)
    if not rows:
        raise ValueError(f"No rows to write for {path}")

    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


def export_standards(output_dir: Path) -> tuple[Path, Path]:
    national_rows = parse_national_text(fetch_pdf_text(NATIONAL_SOURCE["url"]))

    illinois_rows: list[dict[str, str]] = []
    for source in ILLINOIS_SOURCES:
        illinois_rows.extend(
            parse_illinois_text(
                fetch_pdf_text(source["url"]),
                source_name=source["name"],
                source_url=source["url"],
                meet_level=source["meet_level"],
            )
        )

    national_csv = output_dir / "national_standards.csv"
    illinois_csv = output_dir / "illinois_standards.csv"
    write_csv(national_csv, national_rows)
    write_csv(illinois_csv, illinois_rows)
    return national_csv, illinois_csv


def main() -> None:
    parser = argparse.ArgumentParser(description="Export national and Illinois swim standards CSV files.")
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path.cwd(),
        help="Directory where national_standards.csv and illinois_standards.csv will be written.",
    )
    args = parser.parse_args()

    national_csv, illinois_csv = export_standards(args.output_dir)
    print(f"Wrote {national_csv}")
    print(f"Wrote {illinois_csv}")


if __name__ == "__main__":
    main()
