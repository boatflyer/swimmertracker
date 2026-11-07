from __future__ import annotations

import re
from datetime import date
from typing import Any


def compute_status(*, result_count: int, last_error: str | None) -> str:
    if last_error:
        return "error"
    if result_count > 0:
        return "ready"
    return "empty"


def age_on_date(birth_date: str | None, on_date: date | None = None) -> int | None:
    if not birth_date:
        return None
    try:
        born = date.fromisoformat(birth_date)
    except ValueError:
        return None
    reference_date = on_date or date.today()
    return (
        reference_date.year
        - born.year
        - ((reference_date.month, reference_date.day) < (born.month, born.day))
    )


def age_group_for_age(age: int | None) -> str | None:
    if age is None or age < 0:
        return None
    if age <= 10:
        return "10 & under"
    if age <= 12:
        return "11-12"
    if age <= 14:
        return "13-14"
    if age <= 16:
        return "15-16"
    if age <= 18:
        return "17-18"
    return ">18"


def coach_age_band_for_age(age: int | None) -> str | None:
    if age is None or age < 0:
        return None
    if age <= 9:
        return "9 & under"
    if age <= 14:
        return str(age)
    if age <= 16:
        return "15-16"
    if age <= 18:
        return "17-18"
    return ">18"


def standards_age_group_for_coach_band(age_band: str) -> str | None:
    normalized = (age_band or "").strip()
    if normalized in {"9 & under", "10", "10 & under"}:
        return "10 & under"
    if normalized in {"11", "12", "11-12"}:
        return "11-12"
    if normalized in {"13", "14", "13-14"}:
        return "13-14"
    if normalized == "15-16":
        return "15-16"
    if normalized == "17-18":
        return "17-18"
    return None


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
    normalized = (event_age or "").upper()
    mapped = mapping.get(normalized)
    if mapped is not None:
        return mapped
    bounds = event_age_bounds(event_age)
    if bounds is None:
        return None
    minimum, maximum = bounds
    if minimum <= 10 and maximum <= 10:
        return "10 & under"
    if minimum >= 11 and maximum <= 12:
        return "11-12"
    if minimum >= 13 and maximum <= 14:
        return "13-14"
    if minimum >= 15 and maximum <= 16:
        return "15-16"
    if minimum >= 17 and maximum <= 18:
        return "17-18"
    return None


def event_age_label(low_age: int | None, high_age: int | None) -> str | None:
    if low_age is None or high_age is None or low_age < 0 or high_age < low_age:
        return None
    return f"{low_age}-{high_age}"


def event_age_bounds(event_age: str | None) -> tuple[int, int] | None:
    normalized = " ".join(str(event_age or "").upper().replace("&", " ").split())
    if not normalized:
        return None
    compact = re.sub(r"[^A-Z0-9]", "", normalized)
    aliases = {
        "OPEN": (0, 109),
        "SENIOR": (0, 109),
        "UN08": (0, 8),
        "0910": (9, 10),
        "10U": (0, 10),
        "1112": (11, 12),
        "UN12": (0, 12),
        "1314": (13, 14),
        "UN14": (0, 14),
        "1516": (15, 16),
        "1718": (17, 18),
    }
    if compact in aliases:
        return aliases[compact]
    numbers = [int(value) for value in re.findall(r"\d+", normalized)]
    if len(numbers) == 2 and 0 <= numbers[0] <= numbers[1] <= 109:
        return numbers[0], numbers[1]
    if len(numbers) == 1 and normalized.endswith(("U", "UNDER")):
        return 0, numbers[0]
    return None


def event_age_matches_groups(
    event_age: str | None, age_groups: tuple[str, ...] | list[str]
) -> bool | None:
    event_bounds = event_age_bounds(event_age)
    if event_bounds is None:
        return None
    event_minimum, event_maximum = event_bounds
    for age_group in age_groups:
        group_minimum, group_maximum = age_group_bounds(age_group)
        if group_minimum is None and group_maximum is None:
            continue
        effective_minimum = 0 if group_minimum is None else group_minimum
        effective_maximum = 109 if group_maximum is None else group_maximum
        if effective_minimum <= event_maximum and event_minimum <= effective_maximum:
            return True
    return False


def standards_gender(gender: str) -> str | None:
    return {"M": "Male", "F": "Female"}.get(gender)


def standards_course(course: str | None) -> str | None:
    return {"Y": "SCY", "M": "SCM", "S": "SCM", "L": "LCM"}.get((course or "").upper())


def normalize_round_name(round_name: str | None) -> str | None:
    normalized = " ".join(
        str(round_name or "").strip().replace("_", " ").replace("-", " ").split()
    ).upper()
    if not normalized:
        return None
    aliases = {
        "P": "Prelims",
        "PRE": "Prelims",
        "PRELIM": "Prelims",
        "PRELIMS": "Prelims",
        "PRELIMINARY": "Prelims",
        "PRELIMINARIES": "Prelims",
        "F": "Finals",
        "FIN": "Finals",
        "FINAL": "Finals",
        "FINALS": "Finals",
        "S": "Swim-off",
        "SO": "Swim-off",
        "SWIM OFF": "Swim-off",
        "SWIMOFF": "Swim-off",
    }
    return aliases.get(normalized, str(round_name).strip())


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


def standards_event_components(event_name: str) -> tuple[int, str] | None:
    parts = " ".join(str(event_name or "").upper().split()).split(" ", 1)
    if len(parts) != 2:
        return None
    try:
        distance = int(parts[0])
    except ValueError:
        return None
    stroke = {
        "FR": "1",
        "BK": "2",
        "BR": "3",
        "FL": "4",
        "IM": "5",
    }.get(parts[1])
    if distance <= 0 or stroke is None:
        return None
    return distance, stroke


def parse_swim_time_text(value: str) -> float | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        if ":" not in text:
            seconds = float(text)
        else:
            pieces = text.split(":")
            if len(pieces) not in {2, 3}:
                return None
            seconds = float(pieces[-1])
            if not 0 <= seconds < 60:
                return None
            minutes = int(pieces[-2])
            hours = int(pieces[0]) if len(pieces) == 3 else 0
            if minutes < 0 or (len(pieces) == 3 and not 0 <= minutes < 60):
                return None
            seconds += minutes * 60 + hours * 3600
    except ValueError:
        return None
    if not 0 < seconds < 36000:
        return None
    return round(seconds, 2)


def format_swim_time_seconds(value: float) -> str:
    seconds = round(float(value), 2)
    if seconds < 60:
        return f"{seconds:.2f}"
    minutes = int(seconds) // 60
    remainder = seconds - minutes * 60
    return f"{minutes}:{remainder:05.2f}"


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
    if age <= 18:
        return "15-18"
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
    if normalized in {"9 & under", "9&U"}:
        return None, 9
    if normalized in {"10", "11", "12", "13", "14"}:
        age = int(normalized)
        return age, age
    if normalized == "10 & under":
        return None, 10
    if normalized == "11-12":
        return 11, 12
    if normalized == "13-14":
        return 13, 14
    if normalized == "15-16":
        return 15, 16
    if normalized == "15-18":
        return 15, 18
    if normalized == "17-18":
        return 17, 18
    if normalized == ">18":
        return 19, None
    return None, None


def age_matches_group(age: int | None, age_group: str) -> bool:
    if age is None:
        return False
    minimum, maximum = age_group_bounds(age_group)
    if minimum is None and maximum is None:
        return False
    if minimum is not None and age < minimum:
        return False
    if maximum is not None and age > maximum:
        return False
    return True


def age_matches_any_group(
    age: int | None, age_groups: tuple[str, ...] | list[str]
) -> bool:
    return any(age_matches_group(age, age_group) for age_group in age_groups)
