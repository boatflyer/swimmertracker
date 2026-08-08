from __future__ import annotations

from typing import Any, TypedDict


class ExportAthlete(TypedDict):
    name: str
    previous_best: dict[str, dict[str, Any]]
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
    current_groups: list[str]
    group_basis_date: str | None
    group_basis_kind: str | None
    group_basis_source: str | None
    columns: list[str]
    standard_rows: list[dict[str, Any]]
    cut_rows: list[dict[str, Any]]
    athletes: list[ExportAthlete]
