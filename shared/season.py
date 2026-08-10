from __future__ import annotations

from datetime import date


SEASON_EPOCH_YEAR = 1996


def _season_id_for_start_year(start_year: int) -> int:
    return int(start_year) - SEASON_EPOCH_YEAR


def dashboard_season_id_for_date(value: date) -> int:
    """Return the dashboard season, which rolls over on August 1."""
    start_year = value.year if value.month >= 8 else value.year - 1
    return _season_id_for_start_year(start_year)


def meet_season_id_for_date(value: date) -> int:
    """Return the meet/result season, which rolls over on September 1."""
    start_year = value.year if value.month >= 9 else value.year - 1
    return _season_id_for_start_year(start_year)


def season_label(season_id: int | str | None) -> str:
    if season_id in (None, ""):
        return ""
    start_year = SEASON_EPOCH_YEAR + int(season_id)
    return f"{str(start_year)[-2:]}-{str(start_year + 1)[-2:]}"


def season_year_label(season_id: int | str | None) -> str:
    if season_id in (None, ""):
        return ""
    start_year = SEASON_EPOCH_YEAR + int(season_id)
    return f"{start_year}-{start_year + 1}"


def course_type_for_date(value: date) -> str:
    return "short" if value.month >= 8 else "long"


def course_code(value: str | None) -> str | None:
    normalized = str(value or "").strip().upper()
    aliases = {"Y": "Y", "SCY": "Y", "S": "S", "SCM": "S", "M": "S", "L": "L", "LCM": "L"}
    return aliases.get(normalized)


def course_label(code: str | None) -> str:
    return {"Y": "SCY", "S": "SCM", "L": "LCM"}.get(course_code(code) or "", "")


def course_type(value: str | None) -> str | None:
    normalized = str(value or "").strip().lower()
    if normalized in {"short", "short course"}:
        return "short"
    if normalized in {"long", "long course"}:
        return "long"
    code = course_code(value)
    if code in {"Y", "S"}:
        return "short"
    if code == "L":
        return "long"
    return None


def course_type_label(value: str | None) -> str:
    return {"short": "Short Course", "long": "Long Course"}.get(course_type(value) or "", "")


def roster_season_label(season_id: int | str | None, value: str | None) -> str:
    year = season_year_label(season_id)
    label = course_type_label(value)
    return " ".join(part for part in (year, label) if part)


def previous_roster_season(season_id: int, value: str) -> tuple[int, str]:
    normalized = course_type(value)
    if normalized == "long":
        return int(season_id), "short"
    return int(season_id) - 1, "long"
