from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Literal


SEASON_EPOCH_YEAR = 1996
CourseType = Literal["short", "long"]


@dataclass(frozen=True, slots=True)
class CourseSeason:
    """Canonical roster/competition period identified by year and course type.

    ``season_id`` names the September-through-August result year. A seasonal
    roster is keyed by ``(season_id, course_type)``. Pool course (Y/S/L) is a
    separate result dimension and must never be inferred from this object.
    """

    season_id: int
    course_type: CourseType

    @property
    def start_year(self) -> int:
        return SEASON_EPOCH_YEAR + self.season_id

    @property
    def end_year(self) -> int:
        return self.start_year + 1

    @property
    def key(self) -> str:
        return f"{self.season_id}:{self.course_type}"

    @property
    def default_course_code(self) -> str:
        return "L" if self.course_type == "long" else "Y"

    @property
    def label(self) -> str:
        return f"{self.start_year}-{self.end_year} {self.course_type.title()} Course"

    @property
    def roster_available_on(self) -> date:
        if self.course_type == "long":
            return date(self.end_year, 3, 1)
        return date(self.start_year, 8, 1)

    @property
    def competition_starts_on(self) -> date:
        if self.course_type == "long":
            return date(self.end_year, 4, 1)
        return date(self.start_year, 9, 1)

    @property
    def competition_ends_on(self) -> date:
        if self.course_type == "long":
            return date(self.end_year, 8, 31)
        return date(self.end_year, 3, 31)

    def is_available(self, as_of: date) -> bool:
        return self.roster_available_on <= as_of

    def contains_meet_date(self, value: date) -> bool:
        return self.competition_starts_on <= value <= self.competition_ends_on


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
    return current_course_season(value).course_type


def meet_course_type_for_date(value: date) -> str:
    return meet_course_season(value).course_type


def meet_course_type_for_date_value(value: date | str | None) -> str | None:
    if isinstance(value, date):
        return meet_course_type_for_date(value)
    try:
        parsed = date.fromisoformat(str(value or "")[:10])
    except ValueError:
        return None
    return meet_course_type_for_date(parsed)


def meet_course_type_for_date_sql(
    date_expression: str, fallback_course_expression: str = "NULL"
) -> str:
    return f"""
        CASE
            WHEN {date_expression} IS NOT NULL AND length({date_expression}) >= 7
                THEN CASE WHEN CAST(substr({date_expression}, 6, 2) AS INTEGER) BETWEEN 4 AND 8 THEN 'long' ELSE 'short' END
            WHEN {fallback_course_expression} = 'L' THEN 'long'
            ELSE 'short'
        END
    """


def course_code(value: str | None) -> str | None:
    normalized = str(value or "").strip().upper()
    aliases = {
        "Y": "Y",
        "SCY": "Y",
        "S": "S",
        "SCM": "S",
        "M": "S",
        "L": "L",
        "LCM": "L",
    }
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
    return {"short": "Short Course", "long": "Long Course"}.get(
        course_type(value) or "", ""
    )


def roster_season_label(season_id: int | str | None, value: str | None) -> str:
    if season_id in (None, ""):
        return course_type_label(value)
    normalized = course_type(value)
    if normalized is None:
        return season_year_label(season_id)
    return course_season(int(season_id), normalized).label


def course_season(season_id: int | str, value: str) -> CourseSeason:
    normalized = course_type(value)
    if normalized not in {"short", "long"}:
        raise ValueError("Choose a valid course season.")
    return CourseSeason(int(season_id), normalized)


def current_course_season(value: date) -> CourseSeason:
    selected_course_type: CourseType = (
        "long" if 3 <= value.month <= 7 else "short"
    )
    return CourseSeason(dashboard_season_id_for_date(value), selected_course_type)


def meet_course_season(value: date) -> CourseSeason:
    selected_course_type: CourseType = (
        "long" if 4 <= value.month <= 8 else "short"
    )
    return CourseSeason(meet_season_id_for_date(value), selected_course_type)


def is_course_season_available(
    season_id: int | str,
    value: str,
    *,
    as_of: date | None = None,
) -> bool:
    return course_season(season_id, value).is_available(as_of or date.today())


def is_season_year_available(
    season_id: int | str, *, as_of: date | None = None
) -> bool:
    return course_season(season_id, "short").is_available(as_of or date.today())


def season_course_sort_key(
    season_id: int | str, value: str | None
) -> tuple[int, int, int]:
    code = course_code(value)
    normalized = course_type(value)
    course_rank = 0 if normalized == "long" else 1
    short_course_rank = 0 if code in {None, "Y"} else 1
    return -int(season_id), course_rank, short_course_rank


def previous_roster_season(season_id: int, value: str) -> tuple[int, str]:
    normalized = course_type(value)
    if normalized == "long":
        return int(season_id), "short"
    return int(season_id) - 1, "long"
