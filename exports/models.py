from __future__ import annotations

from typing import Any, TypedDict


class ExportAthlete(TypedDict):
    name: str
    previous_best: dict[str, dict[str, Any]]
    season_best: dict[str, dict[str, Any]]
    meets: list[dict[str, Any]]


class ExportSheet(TypedDict):
    title: str
    season_id: int
    season_label: str
    previous_season_id: int | None
    previous_season_label: str
    course: str
    course_code: str
    gender: str
    swimmer_age: int
    age_group: str
    columns: list[str]
    standard_rows: list[dict[str, Any]]
    cut_rows: list[dict[str, Any]]
    athletes: list[ExportAthlete]
