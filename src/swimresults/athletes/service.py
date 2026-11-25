from __future__ import annotations
from swimresults.results.standards.cache import with_standards_connection
from swimresults.shared.ages import assignment_metadata
from swimresults.shared.championship_calendar import AgeContextResolver

import logging

import sqlite3

from datetime import date
from typing import Any, Callable


from swimresults.shared.championship_calendar import AgeGroupContext, contexts_for_age_groups

from swimresults.shared.constants import AGE_GROUPS

from swimresults.shared.name_utils import person_name_sort_key

from swimresults.shared.season import (
    is_course_season_available,
    is_season_year_available,
    roster_season_label,
)

from swimresults.shared.time_utils import (
    age_group_for_age,
    coach_age_band_for_age,
    compute_status,
    season_label,
)



from swimresults.results.standards.service import (
    classify_illinois_qualifiers,
    classify_standard,
    current_club_achievements,
)
from swimresults.results.standards.history import add_historical_swim_contexts, classify_historical_swim


from swimresults.athletes.repository import (
    fetch_available_season_ids,
    fetch_swimmer_detail_results,
    fetch_swimmer_detail_swimmer_row,
    fetch_swimmer_result_meets,
    fetch_swimmer_result_seasons,
    fetch_swimmer_summary_rows,
)

logger = logging.getLogger(__name__)


def _selected_roster_scope(season_key: str) -> tuple[int | None, str | None]:
    season_id, separator, selected_course_type = str(season_key).partition(":")
    if (
        not separator
        or not season_id.isdigit()
        or selected_course_type not in {"short", "long"}
    ):
        return None, None
    return int(season_id), selected_course_type


def available_seasons(
    connection: sqlite3.Connection,
    *,
    season_label_fn: Callable[[int | str | None], str] = season_label,
) -> list[dict[str, Any]]:
    season_ids = [
        season_id
        for season_id in fetch_available_season_ids(connection)
        if is_season_year_available(season_id)
    ]
    return [
        {"id": season_id, "label": season_label_fn(season_id)}
        for season_id in season_ids
    ]


def fetch_swimmer_summaries(
    connection: sqlite3.Connection,
    *,
    search: str = "",
    gender: str = "",
    age_group: str = "",
    age_groups: tuple[str, ...] = (),
    compute_status_fn: Callable[..., str] = compute_status,
    age_group_for_age_fn: Callable[[int | None], str | None] = coach_age_band_for_age,
    age_contexts: tuple[AgeGroupContext, ...] = (),
    season_key: str = "",
    meet_ids: tuple[int, ...] = (),
) -> list[dict[str, Any]]:
    selected_age_groups = tuple(
        dict.fromkeys(age_groups or ((age_group,) if age_group else ()))
    )
    selected_season_id, selected_course_type = _selected_roster_scope(season_key)
    rows = fetch_swimmer_summary_rows(
        connection,
        search=search,
        gender=gender,
        age_groups=selected_age_groups or tuple(context.age_group for context in age_contexts),
        season_id=selected_season_id,
        course_type=selected_course_type,
        meet_ids=meet_ids,
    )
    summaries: list[dict[str, Any]] = []
    for summary in rows:
        summary["eligibility_age"] = summary.pop("_eligibility_age", None)
        summary["courses"] = sorted(
            filter(None, (summary.get("courses") or "").split(","))
        )
        summary["status"] = compute_status_fn(
            result_count=summary["result_count"], last_error=summary["last_error"]
        )
        if summary["status"] == "error":
            continue
        metadata = assignment_metadata(summary.pop("_season_assignment", None))
        current_groups = metadata["current_groups"]
        summary["age_group"] = ", ".join(current_groups) or "Unknown age group"
        summary.update(metadata)
        summary.pop("_birth_date", None)
        summaries.append(summary)
    summaries.sort(key=lambda summary: person_name_sort_key(summary.get("name")))
    logger.info(
        "fetched swimmer summaries search=%r gender=%s age_groups=%s count=%s",
        search,
        gender,
        selected_age_groups,
        len(summaries),
    )
    return summaries


@with_standards_connection
def fetch_swimmer_detail(
    connection: sqlite3.Connection,
    swimmer_id: int,
    *,
    event_search: str = "",
    roster_key: str = "",
    season_key: str = "",
    meet_ids: tuple[int, ...] = (),
    pb_only: bool = False,
    compute_status_fn: Callable[..., str] = compute_status,
    age_group_for_age_fn: Callable[[int | None], str | None] = coach_age_band_for_age,
    classify_standard_fn: Callable[
        [dict[str, Any], str], dict[str, Any]
    ] = classify_standard,
    classify_illinois_qualifiers_fn: Callable[
        [dict[str, Any], str], dict[str, Any]
    ] = classify_illinois_qualifiers,
    age_contexts: tuple[AgeGroupContext, ...] = (),
) -> dict[str, Any] | None:
    selected_contexts = age_contexts or contexts_for_age_groups(AGE_GROUPS)
    roster_season_id, roster_course_type = _selected_roster_scope(roster_key)
    result_season_id, result_course_type = _selected_roster_scope(season_key)
    if result_season_id is None or result_course_type is None:
        selected_season_id = ""
        selected_course_type = ""
        season_key = ""
    else:
        selected_season_id = str(result_season_id)
        selected_course_type = result_course_type
    swimmer = fetch_swimmer_detail_swimmer_row(
        connection,
        swimmer_id,
        season_id=roster_season_id,
        course_type=roster_course_type,
        meet_ids=meet_ids,
    )
    if swimmer is None:
        logger.info("swimmer detail not found swimmer_id=%s", swimmer_id)
        return None
    swimmer["eligibility_age"] = swimmer.pop("_eligibility_age", None)
    saved_metadata = assignment_metadata(swimmer.pop("_season_assignment", None))
    swimmer["status"] = compute_status_fn(
        result_count=swimmer["result_count"], last_error=swimmer["last_error"]
    )
    if swimmer["status"] == "error":
        return None
    results = fetch_swimmer_detail_results(
        connection,
        swimmer_id,
        event_search=event_search,
        season_id=selected_season_id,
        course_type=selected_course_type,
        meet_ids=meet_ids,
        pb_only=pb_only,
    )
    add_historical_swim_contexts(
        connection, results, {swimmer_id: swimmer.get("_birth_date")}, swimmer_id=swimmer_id,
    )
    available_season_options = [
        {
            "value": f"{int(row['season_id'])}:{row['course_type']}",
            "season_id": int(row["season_id"]),
            "course_type": str(row["course_type"]),
            "label": roster_season_label(
                int(row["season_id"]), str(row["course_type"])
            ),
        }
        for row in fetch_swimmer_result_seasons(connection, swimmer_id)
        if is_course_season_available(
            int(row["season_id"]), str(row["course_type"]), as_of=date.today()
        )
    ]
    available_meets = fetch_swimmer_result_meets(
        connection,
        swimmer_id,
        season_id=selected_season_id,
        course_type=selected_course_type,
    )

    resolver = AgeContextResolver()
    resolved = resolver.resolve(swimmer.get("_birth_date"), swimmer.get("swimmer_age"), selected_contexts)
    metadata = resolved.metadata()
    selected_age = resolved.standards_age
    swimmer["age_group"] = ", ".join(saved_metadata["current_groups"]) or "Unknown age group"
    swimmer["standards_age"] = selected_age
    current_eligibility = {swimmer.get("_birth_date"): (selected_age, metadata)}
    for result in results:
        birth_date = result.get("_birth_date") or swimmer.get("_birth_date")
        result["history_age_group"] = age_group_for_age(result.get("swimmer_age"))
        if birth_date not in current_eligibility:
            current_eligibility[birth_date] = (
                resolver.resolve(birth_date, swimmer.get("swimmer_age"), selected_contexts).standards_age,
                resolver.resolve(birth_date, swimmer.get("swimmer_age"), selected_contexts).metadata(),
            )
        result_age, result_metadata = current_eligibility[birth_date]
        result["competition_age"] = result_age
        result["current_swimmer_age"] = swimmer.get("swimmer_age")
        comparison = {
            **classify_standard_fn(result, swimmer["gender"]),
            **classify_illinois_qualifiers_fn(result, swimmer["gender"]),
        }
        if result.get("is_manual_pb"):
            result.update(comparison)
            result["standards_basis"] = {"kind": "current_comparison"}
        else:
            comparison["club_achievements"] = current_club_achievements(comparison)
            result.update(classify_historical_swim(
                result, swimmer["gender"], context=result.pop("_historical_context"),
            ))
            result["current_comparison"] = comparison
        result.pop("source_meet_name", None)
        if age_contexts:
            result.update(result_metadata)
        result.pop("_birth_date", None)
        result.pop("personal_best_seconds", None)

    swimmer.update(saved_metadata)
    swimmer.pop("_birth_date", None)

    return {
        "swimmer": swimmer,
        "results": results,
        "available_season_options": available_season_options,
        "available_meets": available_meets,
        "available_age_groups": AGE_GROUPS,
        "filters": {
            "season_key": season_key,
            "meet_ids": list(meet_ids),
            "pb_only": pb_only,
        },
    }
