from __future__ import annotations

import logging
import sqlite3
from typing import Any, Callable

from shared.constants import AGE_GROUPS

from .repository import (
    fetch_available_season_ids,
    fetch_swimmer_available_courses,
    fetch_swimmer_available_seasons,
    fetch_swimmer_detail_results,
    fetch_swimmer_detail_swimmer_row,
    fetch_swimmer_summary_rows,
)


logger = logging.getLogger(__name__)


def available_seasons(
    connection: sqlite3.Connection,
    *,
    season_label_fn: Callable[[int | str | None], str],
) -> list[dict[str, Any]]:
    season_ids = fetch_available_season_ids(connection)
    return [{"id": season_id, "label": season_label_fn(season_id)} for season_id in season_ids]


def fetch_swimmer_summaries(
    connection: sqlite3.Connection,
    *,
    search: str = "",
    gender: str = "",
    age_group: str = "",
    compute_status_fn: Callable[..., str],
    age_group_for_age_fn: Callable[[int | None], str | None],
) -> list[dict[str, Any]]:
    rows = fetch_swimmer_summary_rows(connection, search=search, gender=gender)

    summaries: list[dict[str, Any]] = []
    for summary in rows:
        summary["courses"] = sorted(filter(None, (summary.get("courses") or "").split(",")))
        summary["status"] = compute_status_fn(result_count=summary["result_count"], last_error=summary["last_error"])
        if summary["status"] != "ready":
            continue
        summary["age_group"] = age_group_for_age_fn(summary.get("swimmer_age"))
        if age_group and summary["age_group"] != age_group:
            continue
        summaries.append(summary)
    logger.info(
        "fetched swimmer summaries search=%r gender=%s age_group=%s count=%s",
        search,
        gender,
        age_group,
        len(summaries),
    )
    return summaries


def fetch_swimmer_detail(
    connection: sqlite3.Connection,
    swimmer_id: int,
    *,
    event_search: str = "",
    course: str = "",
    season_id: str = "",
    pb_only: bool = False,
    compute_status_fn: Callable[..., str],
    age_group_for_age_fn: Callable[[int | None], str | None],
    classify_standard_fn: Callable[[dict[str, Any], str], dict[str, Any]],
    classify_illinois_qualifiers_fn: Callable[[dict[str, Any], str], dict[str, Any]],
) -> dict[str, Any] | None:
    swimmer = fetch_swimmer_detail_swimmer_row(connection, swimmer_id)
    if swimmer is None:
        logger.info("swimmer detail not found swimmer_id=%s", swimmer_id)
        return None

    results = fetch_swimmer_detail_results(
        connection,
        swimmer_id,
        event_search=event_search,
        course=course,
        season_id=season_id,
        pb_only=pb_only,
    )
    available_courses = fetch_swimmer_available_courses(connection, swimmer_id)
    available_seasons = fetch_swimmer_available_seasons(connection, swimmer_id)

    swimmer["status"] = compute_status_fn(result_count=swimmer["result_count"], last_error=swimmer["last_error"])
    swimmer["age_group"] = age_group_for_age_fn(swimmer.get("swimmer_age"))
    if swimmer["status"] != "ready":
        logger.info("swimmer detail unavailable swimmer_id=%s status=%s", swimmer_id, swimmer["status"])
        return None

    for result in results:
        result.update(classify_standard_fn(result, swimmer["gender"]))
        result.update(classify_illinois_qualifiers_fn(result, swimmer["gender"]))

    return {
        "swimmer": swimmer,
        "results": results,
        "available_courses": available_courses,
        "available_seasons": available_seasons,
        "available_age_groups": AGE_GROUPS,
    }
