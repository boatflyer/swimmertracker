from __future__ import annotations

from typing import Literal, TypedDict


RelayType = Literal["200_free", "400_free", "800_free", "200_medley", "400_medley"]


class RelayLeg(TypedDict):
    stroke: str
    swimmer_id: int | None
    swimmer: str | None
    time_seconds: float | None
    time_display: str | None
    meet_name: str | None


class RelayLineup(TypedDict):
    total_seconds: float | None
    total_display: str | None
    legs: list[RelayLeg]


class RelayResult(TypedDict):
    relay_type: str
    filters: dict[str, str | int | None]
    warning: str | None
    optimal: RelayLineup
    alternates: list[RelayLineup]
    available_swimmers: list[dict[str, float | str | int | None]]
