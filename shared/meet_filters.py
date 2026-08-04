from __future__ import annotations

from typing import Any

from .constants import FMC_2526_MANUAL_MEET_FILTERS, FMC_TEAM_MEET_KEYWORDS, MEET_STANDARD_RULES
from .time_utils import normalize_match_text, standards_age_group_for_coach_band


def manual_spreadsheet_meet_filters(*, season_id: int, age_group: str) -> tuple[dict[str, Any], ...]:
    if season_id != 29:
        return ()
    standards_group = standards_age_group_for_coach_band(age_group) or age_group
    return FMC_2526_MANUAL_MEET_FILTERS.get(standards_group, ())


def include_manual_spreadsheet_meet(
    *,
    filters: tuple[dict[str, Any], ...],
    meet_name: str | None,
    meet_date: str | None,
) -> bool:
    normalized_name = normalize_match_text(meet_name)
    if not normalized_name:
        return False

    date_suffix = (meet_date or "")[5:10] if meet_date else ""
    if not date_suffix:
        return False

    for rule in filters:
        if date_suffix not in rule["dates"]:
            continue
        if any(token in normalized_name for token in rule["tokens"]):
            return True
    return False


def likely_fmc_team_meet(meet_name: str | None) -> bool:
    normalized_name = normalize_match_text(meet_name)
    if not normalized_name:
        return False
    return any(keyword in normalized_name for keyword in FMC_TEAM_MEET_KEYWORDS)


def standard_context_text(result: dict[str, Any]) -> str:
    return " ".join(
        str(result.get(key) or "")
        for key in ("meet_name", "round_name", "event_name", "source_url", "result_url")
    )


def resolve_standard_rule(result: dict[str, Any]) -> dict[str, Any] | None:
    context = standard_context_text(result)
    if not context.strip():
        return None
    for rule in MEET_STANDARD_RULES:
        if any(pattern.search(context) for pattern in rule["patterns"]):
            return rule
    return None
