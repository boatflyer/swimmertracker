from __future__ import annotations

from typing import Any, TypedDict


class SwimmerSummary(TypedDict):
    swimmer_id: int
    name: str
    gender: str
    swimmer_age: int | None
    age_group: str | None
    status: str
    result_count: int
    event_count: int
    meet_count: int
    latest_meet_date: str | None
    courses: list[str]


class SwimmerDetail(TypedDict):
    swimmer: dict[str, Any]
    results: list[dict[str, Any]]
    available_season_options: list[dict[str, Any]]
    available_meets: list[dict[str, Any]]
    available_age_groups: list[str]
    filters: dict[str, Any]
