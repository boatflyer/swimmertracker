from __future__ import annotations

from typing import Any, TypedDict


class SpreadsheetFilters(TypedDict):
    season_id: int | None
    season_label: str
    gender: str
    age_group: str
    course: str


class SpreadsheetPayload(TypedDict):
    filters: SpreadsheetFilters
    columns: list[str]
    standard_rows: list[dict[str, Any]]
    top_cut_rows: list[dict[str, Any]]
    athletes: list[dict[str, Any]]
