from __future__ import annotations

import logging

import sqlite3

from datetime import date
from typing import Any, Callable


from swimresults.shared.championship_calendar import (
    AgeGroupContext,
    contexts_for_age_groups,
    group_metadata,
    standards_age_for_contexts,
)

from swimresults.shared.constants import AGE_GROUPS

from swimresults.shared.name_utils import person_name_sort_key

from swimresults.shared.season import (
    is_course_season_available,
    is_season_year_available,
    roster_season_label,
)

from swimresults.shared.time_utils import (
    coach_age_band_for_age,
    compute_status,
    season_label,
)


from swimresults.athletes.rosters.service import current_course_type, current_season_id

from swimresults.results.standards.service import (
    classify_illinois_qualifiers,
    classify_standard,
)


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
    selected_contexts = age_contexts or contexts_for_age_groups(selected_age_groups)
    display_contexts = selected_contexts or contexts_for_age_groups(AGE_GROUPS)
    selected_season_id, selected_course_type = _selected_roster_scope(season_key)
    rows = fetch_swimmer_summary_rows(
        connection,
        search=search,
        gender=gender,
        age_contexts=selected_contexts,
        season_id=selected_season_id,
        course_type=selected_course_type,
        meet_ids=meet_ids,
    )
    historical = (
        selected_season_id is not None
        and selected_course_type is not None
        and (selected_season_id, selected_course_type)
        != (current_season_id(), current_course_type())
    )
    summaries: list[dict[str, Any]] = []
    for summary in rows:
        eligibility_age = summary.pop("_eligibility_age", None)
        historical_age = (
            int(eligibility_age) if historical and eligibility_age is not None else None
        )
        if historical_age is not None:
            if historical_age < 0:
                continue
            summary["swimmer_age"] = historical_age
            summary["_birth_date"] = None
        summary["courses"] = sorted(
            filter(None, (summary.get("courses") or "").split(","))
        )
        summary["status"] = compute_status_fn(
            result_count=summary["result_count"], last_error=summary["last_error"]
        )
        if summary["status"] == "error":
            continue
        metadata = group_metadata(
            summary.get("_birth_date"), summary.get("swimmer_age"), display_contexts
        )
        current_groups = list(metadata["current_groups"])
        if selected_age_groups and not set(selected_age_groups).intersection(
            current_groups
        ):
            continue
        summary["age_group"] = (
            current_groups[0]
            if current_groups
            else age_group_for_age_fn(summary.get("swimmer_age"))
        )
        if selected_age_groups:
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
    eligibility_age = swimmer.pop("_eligibility_age", None)
    if (
        roster_season_id is not None
        and roster_course_type is not None
        and (roster_season_id, roster_course_type)
        != (current_season_id(), current_course_type())
        and eligibility_age is not None
    ):
        historical_age = int(eligibility_age)
        if historical_age < 0:
            return None
        swimmer["swimmer_age"] = historical_age
        swimmer["_birth_date"] = None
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

    metadata = group_metadata(
        swimmer.get("_birth_date"), swimmer.get("swimmer_age"), selected_contexts
    )
    current_groups = list(metadata["current_groups"])
    selected_age = standards_age_for_contexts(
        swimmer.get("_birth_date"),
        swimmer.get("swimmer_age"),
        selected_contexts,
    )
    swimmer["age_group"] = (
        current_groups[0] if current_groups else age_group_for_age_fn(selected_age)
    )
    swimmer["standards_age"] = selected_age
    for result in results:
        from swimresults.shared.time_utils import age_group_for_age

        swim_year = (
            1996 + int(result["season_id"]) + 1
            if result.get("season_id") is not None
            else None
        )
        historical_contexts = (
            contexts_for_age_groups(
                AGE_GROUPS, course=result.get("event_course"), cycle_year=swim_year
            )
            if swim_year
            else selected_contexts
        )
        result["history_age_group"] = age_group_for_age(
            standards_age_for_contexts(
                result.get("_birth_date") or swimmer.get("_birth_date"),
                result.get("swimmer_age"),
                historical_contexts,
            )
        )
        result_metadata = group_metadata(
            result.get("_birth_date") or swimmer.get("_birth_date"),
            swimmer.get("swimmer_age"),
            selected_contexts,
        )
        result_age = standards_age_for_contexts(
            result.get("_birth_date") or swimmer.get("_birth_date"),
            swimmer.get("swimmer_age"),
            selected_contexts,
        )
        result["current_swimmer_age"] = result_age
        result.update(classify_standard_fn(result, swimmer["gender"]))
        result.update(classify_illinois_qualifiers_fn(result, swimmer["gender"]))
        result.pop("source_meet_name", None)
        if age_contexts:
            result.update(result_metadata)
        result.pop("_birth_date", None)
        result.pop("personal_best_seconds", None)

    if age_contexts:
        swimmer.update(metadata)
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
