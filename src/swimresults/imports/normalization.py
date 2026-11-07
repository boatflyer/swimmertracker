from __future__ import annotations
import re
import hashlib
import zlib
from swimresults.imports.models import ParsedMeet, ParsedAthlete
from swimresults.shared.season import meet_season_id_for_date

STROKE_LETTER_TO_INT = {"A": 1, "B": 2, "C": 3, "D": 4, "E": 5}

STROKE_LETTER_TO_CODE = {"A": "FR", "B": "BK", "C": "BR", "D": "FL", "E": "IM"}

ROUND_LETTER_TO_NAME = {
    "P": "Prelims",
    "M": "Semifinals",
    "F": "Finals",
    "S": "Swim-off",
}

COURSE_LETTER_TO_CODE = {"Y": "Y", "S": "S", "L": "L", "M": "S"}

UNAFFILIATED_TEAM_CODE = "UN0"

CSV_HEADERS = [
    "source_file",
    "line_number",
    "member_key",
    "usaswimming_id",
    "source_member_number",
    "gender",
    "last_name",
    "first_name",
    "preferred_name",
    "middle_initial",
    "age",
    "dob",
    "team_code",
]

USASWIMMING_ID_RE = re.compile(r"^[A-Z0-9*]{14}$")


def normalize_text(value: str) -> str:
    return " ".join(value.split())


def normalize_name_key(value: str) -> str:
    cleaned = "".join(
        character.lower() if character.isalnum() else " " for character in (value or "")
    )
    return " ".join(cleaned.split())


def normalize_team_code(value: str) -> str:
    return "".join(
        character for character in (value or "").upper() if character.isalnum()
    )


def normalize_usaswimming_id(raw_value: str) -> str | None:
    text = "".join(
        character
        for character in (raw_value or "").upper()
        if character.isalnum() or character == "*"
    )
    if not text:
        return None
    if USASWIMMING_ID_RE.fullmatch(text):
        return text
    return None


def swimmer_display_name(swimmer: ParsedAthlete) -> str:
    return " ".join(
        part
        for part in [swimmer.preferred_name or swimmer.first_name, swimmer.last_name]
        if part
    )


def build_member_key(
    swimmer: ParsedAthlete, *, club_swimmer_id: int | None = None
) -> str:
    if swimmer.usaswimming_id:
        return swimmer.usaswimming_id
    if club_swimmer_id is not None:
        return f"FMC-{club_swimmer_id}"
    fallback_parts = [
        swimmer.gender,
        swimmer.last_name,
        swimmer.first_name,
        swimmer.preferred_name,
        swimmer.middle_initial,
        swimmer.dob or "",
        swimmer.team_code,
    ]
    digest = hashlib.sha1(
        "|".join(normalize_text(part).upper() for part in fallback_parts).encode(
            "utf-8"
        )
    ).hexdigest()
    return f"HY3-{digest[:16].upper()}"


def format_time_text(time_seconds: float) -> str:
    if time_seconds >= 60:
        minutes = int(time_seconds) // 60
        remaining = time_seconds - minutes * 60
        return f"{minutes}:{remaining:05.2f}"
    return f"{time_seconds:.2f}"


def derive_season_id(iso_date: str) -> int | None:
    # US short-course season runs September → August. A meet in January–August
    # belongs to the season that started the previous calendar year.
    if not iso_date or len(iso_date) < 7:
        return None
    try:
        year = int(iso_date[0:4])
        month = int(iso_date[5:7])
    except ValueError:
        return None
    from datetime import date

    try:
        return meet_season_id_for_date(date(year, month, 1))
    except ValueError:
        return None


def build_event_id(
    *, stroke_letter: str, distance: int, course: str, num_legs: int = 1
) -> str:
    stroke_int = STROKE_LETTER_TO_INT.get(stroke_letter, 0)
    return f"{stroke_int}|{distance}|{course}|{num_legs}"


def build_event_name(*, stroke_letter: str, distance: int) -> str:
    stroke_code = STROKE_LETTER_TO_CODE.get(stroke_letter, "")
    return f"{distance} {stroke_code}".strip()


def build_meet_id(meet: ParsedMeet) -> int:
    key = f"{meet.name}|{meet.start_date}".encode("utf-8")
    return zlib.crc32(key)
