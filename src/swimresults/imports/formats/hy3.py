from __future__ import annotations

from dataclasses import replace
from swimresults.imports.models import (
    ParsedMeet,
    ParsedAthlete,
    ParsedResult,
    ParsedEvent,
)
from datetime import datetime
from pathlib import Path
from typing import TextIO

from swimresults.imports.normalization import (
    COURSE_LETTER_TO_CODE,
    ROUND_LETTER_TO_NAME,
    STROKE_LETTER_TO_INT,
    normalize_team_code,
    normalize_text,
    normalize_usaswimming_id,
)

from swimresults.shared.time_utils import event_age_label
from swimresults.shared.result_flags import DISQUALIFIED


def parse_age(raw_value: str) -> int | None:
    text = raw_value.strip()
    if not text:
        return None
    try:
        return int(text)
    except ValueError:
        return None


def parse_dob(raw_value: str) -> str | None:
    text = raw_value.strip()
    if not text:
        return None
    if len(text) == 8 and text.isdigit():
        candidate = f"{text[4:8]}-{text[0:2]}-{text[2:4]}"
        try:
            datetime.fromisoformat(candidate)
        except ValueError:
            return None
        return candidate
    return None


def extract_usaswimming_id(padded_d1_record: str) -> tuple[str | None, str]:
    # HY3 exports use one of two D1 layouts:
    #   "legacy" — USAS ID occupies [71:85]; age lives at [69:71], DOB at [87:95]
    #   "hex"    — USAS ID occupies [69:83]; age lives at [97:99], DOB at [88:96]
    # Return the parsed id plus a layout tag so the rest of parse_d1_line
    # knows where to look for age and DOB.
    legacy = normalize_usaswimming_id(padded_d1_record[71:85])
    if legacy:
        return legacy, "legacy"
    hex_form = normalize_usaswimming_id(padded_d1_record[69:83])
    if hex_form:
        return hex_form, "hex"
    return None, "legacy"


def parse_c1_team_code(line: str) -> str:
    # C1 records carry the 4-character team code at offset [2:6]; every D1 that
    # follows belongs to that team until the next C1 (or EOF) resets it.
    record = line.rstrip("\r\n")
    if not record.startswith("C1"):
        return ""
    return normalize_text(record.ljust(130)[2:6])


def format_hy3_date(raw_value: str) -> str:
    text = raw_value.strip()
    if len(text) == 8 and text.isdigit():
        return f"{text[4:8]}-{text[0:2]}-{text[2:4]}"
    return ""


def parse_b1_meet(line: str) -> ParsedMeet | None:
    record = line.rstrip("\r\n")
    if not record.startswith("B1"):
        return None
    padded = record.ljust(130)
    return ParsedMeet(
        name=normalize_text(padded[2:47]),
        venue=normalize_text(padded[47:92]),
        start_date=format_hy3_date(padded[92:100]),
        end_date=format_hy3_date(padded[100:108]),
    )


def parse_e1_line(line: str, *, team_code: str = "") -> ParsedEvent | None:
    record = line.rstrip("\r\n")
    if not record.startswith("E1"):
        return None
    padded = record.ljust(130)
    member = normalize_text(padded[3:8])
    # The distance occupies a 6-char right-justified field at [15:21]; strokes
    # are a single letter at [21:22]. Older notes referenced a 3-char field
    # at [18:21] which silently truncates 1650 into "650".
    dist_str = padded[15:21].strip()
    stroke = padded[21:22]
    if not member or not dist_str:
        return None
    if stroke not in STROKE_LETTER_TO_INT:
        return None
    try:
        distance = int(dist_str)
    except ValueError:
        return None
    if distance <= 0:
        return None
    low_age = parse_age(padded[23:25])
    high_age = parse_age(padded[25:28])
    return ParsedEvent(
        member_number=member,
        team_code=normalize_team_code(team_code),
        distance=distance,
        stroke_letter=stroke,
        event_age=event_age_label(low_age, high_age),
        gender=normalize_text(padded[2:3]),
    )


def parse_e2_line(
    line: str, *, event: ParsedEvent, swimmer_age: int | None = None
) -> ParsedResult | None:
    record = line.rstrip("\r\n")
    if not record.startswith("E2"):
        return None
    padded = record.ljust(130)
    round_letter = padded[2:3]
    if round_letter not in ROUND_LETTER_TO_NAME:
        return None
    time_token = padded[3:11].strip()
    course_letter = padded[11:12]
    if course_letter not in COURSE_LETTER_TO_CODE:
        return None
    try:
        time_seconds = float(time_token)
    except ValueError:
        return None
    if time_seconds <= 0:
        return None
    return ParsedResult(
        member_number=event.member_number,
        team_code=event.team_code,
        distance=event.distance,
        stroke_letter=event.stroke_letter,
        course=COURSE_LETTER_TO_CODE[course_letter],
        round_letter=round_letter,
        time_seconds=time_seconds,
        swimmer_age=swimmer_age,
        event_age=event.event_age,
        gender=event.gender,
    )


def parse_d1_line(
    line: str,
    *,
    source_file: str,
    line_number: int,
    team_code: str,
) -> ParsedAthlete | None:
    record = line.rstrip("\r\n")
    if not record.startswith("D1"):
        return None

    padded = record.ljust(130)
    usaswimming_id, layout = extract_usaswimming_id(padded)
    if layout == "hex":
        age = parse_age(padded[97:99])
        dob = parse_dob(padded[88:96])
    else:
        age = parse_age(padded[69:71])
        dob = parse_dob(padded[87:95])
    return ParsedAthlete(
        source_file=source_file,
        line_number=line_number,
        gender=normalize_text(padded[2:3]),
        source_member_number=normalize_text(padded[3:8]),
        last_name=normalize_text(padded[8:28]),
        first_name=normalize_text(padded[28:48]),
        preferred_name=normalize_text(padded[48:68]),
        middle_initial=normalize_text(padded[68:69]),
        age=age,
        usaswimming_id=usaswimming_id,
        dob=dob,
        team_code=team_code,
        raw_record=record,
    )


def parse_hy3_stream(stream: TextIO, *, source_file: str) -> list[ParsedAthlete]:
    swimmers, _meet, _results = _parse_hy3_stream_full(stream, source_file=source_file)
    return swimmers


def _parse_hy3_stream_full(
    stream: TextIO,
    *,
    source_file: str,
) -> tuple[list[ParsedAthlete], ParsedMeet | None, list[ParsedResult]]:
    swimmers: list[ParsedAthlete] = []
    current_team_code = ""
    last_event: ParsedEvent | None = None
    last_swimmer: ParsedAthlete | None = None
    meet: ParsedMeet | None = None
    results: list[ParsedResult] = []
    active_individual_result: int | None = None
    for line_number, line in enumerate(stream, start=1):
        prefix = line[:2]
        if prefix == "B1" and meet is None:
            meet = parse_b1_meet(line)
            continue
        if prefix == "C1":
            current_team_code = parse_c1_team_code(line)
            last_swimmer = None
            active_individual_result = None
            continue
        if prefix == "D1":
            swimmer = parse_d1_line(
                line,
                source_file=source_file,
                line_number=line_number,
                team_code=current_team_code,
            )
            last_swimmer = swimmer
            if swimmer is not None:
                swimmers.append(swimmer)
            active_individual_result = None
            continue
        if prefix == "E1":
            last_event = parse_e1_line(line, team_code=current_team_code)
            active_individual_result = None
            continue
        if prefix == "E2":
            if last_event is None:
                continue
            swimmer_age = last_swimmer.age if last_swimmer is not None else None
            result = parse_e2_line(line, event=last_event, swimmer_age=swimmer_age)
            if result is not None:
                results.append(result)
                active_individual_result = len(results) - 1
            continue
        if prefix == "H1" and active_individual_result is not None:
            result = results[active_individual_result]
            results[active_individual_result] = replace(
                result,
                flags=tuple(dict.fromkeys((*result.flags, DISQUALIFIED))),
            )
            continue
        if prefix not in {"G1", "H1"}:
            active_individual_result = None
    result_courses = {result.course for result in results}
    if meet is not None and len(result_courses) == 1:
        meet = replace(meet, canonical_course=next(iter(result_courses)))
    return swimmers, meet, results


def parse_hy3_file(input_path: Path) -> list[ParsedAthlete]:
    source_file = str(input_path.resolve())
    with input_path.open("r", encoding="latin-1") as handle:
        return parse_hy3_stream(handle, source_file=source_file)


def parse_hy3_file_full(
    input_path: Path,
) -> tuple[list[ParsedAthlete], ParsedMeet | None, list[ParsedResult]]:
    source_file = str(input_path.resolve())
    with input_path.open("r", encoding="latin-1") as handle:
        return _parse_hy3_stream_full(handle, source_file=source_file)
