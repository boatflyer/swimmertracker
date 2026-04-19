from __future__ import annotations

import re
from typing import Any


def compute_status(*, result_count: int, last_error: str | None) -> str:
    if last_error:
        return "error"
    if result_count > 0:
        return "ready"
    return "empty"


def age_group_for_age(age: int | None) -> str | None:
    if age is None:
        return None
    if age <= 10:
        return "10 & under"
    if age <= 12:
        return "11-12"
    if age <= 14:
        return "13-14"
    if age <= 16:
        return "15-16"
    return "17-18"


def age_group_for_event_age(event_age: str | None) -> str | None:
    mapping = {
        "UN08": "10 & under",
        "0910": "10 & under",
        "10U": "10 & under",
        "1112": "11-12",
        "UN12": "11-12",
        "1314": "13-14",
        "UN14": "13-14",
        "1516": "15-16",
        "1718": "17-18",
    }
    return mapping.get((event_age or "").upper())


def standards_gender(gender: str) -> str | None:
    return {"M": "Male", "F": "Female"}.get(gender)


def standards_course(course: str | None) -> str | None:
    return {"Y": "SCY", "L": "LCM", "S": "SCM", "M": "SCM"}.get(course or "")


def standards_event_name(result: dict[str, Any]) -> str | None:
    stroke = {
        "1": "FR",
        "2": "BK",
        "3": "BR",
        "4": "FL",
        "5": "IM",
        "6": "FR-R",
        "7": "MED-R",
    }.get(str(result.get("event_stroke") or ""))
    distance = result.get("event_distance")
    if not stroke or distance in (None, ""):
        return None
    return f"{distance} {stroke}"


def normalize_illinois_event_name(event: str) -> str | None:
    text = " ".join((event or "").replace("-", " ").split()).title()
    if not text:
        return None
    try:
        distance_text, stroke_text = text.split(" ", 1)
        distance = int(distance_text)
    except ValueError:
        return None
    stroke = {
        "Free": "FR",
        "Back": "BK",
        "Breast": "BR",
        "Fly": "FL",
        "Im": "IM",
    }.get(stroke_text)
    if stroke is None:
        return None
    return f"{distance} {stroke}"


def illinois_age_label(age: int | None) -> str | None:
    if age is None:
        return None
    if age <= 9:
        return "9&U"
    if age <= 14:
        return str(age)
    return None


def season_label(season_id: int | str | None) -> str:
    if season_id in (None, ""):
        return ""
    numeric_season_id = int(season_id)
    start_year = 1996 + numeric_season_id
    end_year = start_year + 1
    return f"{str(start_year)[-2:]}-{str(end_year)[-2:]}"


def event_sort_key(event_name: str) -> tuple[int, int]:
    try:
        distance_text, stroke = event_name.split(" ", 1)
        distance = int(distance_text)
    except ValueError:
        return (99, 9999)
    stroke_order = {"FR": 0, "BK": 1, "BR": 2, "FL": 3, "IM": 4}
    return (stroke_order.get(stroke, 99), distance)


def normalize_match_text(value: str | None) -> str:
    text = re.sub(r"[^a-z0-9]+", " ", (value or "").lower())
    return " ".join(text.split())


def age_group_bounds(age_group: str) -> tuple[int | None, int | None]:
    """Return (min_age, max_age) for the given age group label."""
    normalized = (age_group or "").strip()
    if normalized == "10 & under":
        return None, 10
    if normalized == "11-12":
        return 11, 12
    if normalized == "13-14":
        return 13, 14
    if normalized == "15-16":
        return 15, 16
    if normalized == "17-18":
        return 17, None
    return None, None
