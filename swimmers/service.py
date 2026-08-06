from __future__ import annotations

import logging
import sqlite3
from typing import Any, Callable
from uuid import uuid4

from shared.constants import AGE_GROUPS
from shared.time_utils import age_matches_any_group, age_on_date, coach_age_band_for_age

from imports.service import normalized_name

from .repository import (
    fetch_available_season_ids,
    fetch_swimmer_available_courses,
    fetch_swimmer_available_seasons,
    fetch_swimmer_detail_results,
    fetch_swimmer_detail_swimmer_row,
    fetch_swimmer_summary_rows,
    clear_hy3_swimmer_links,
    create_manual_swimmer_row,
    delete_roster_swimmer_row,
    list_roster_rows,
    update_roster_swimmer_row,
)


logger = logging.getLogger(__name__)


def roster_swimmers(connection: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = list_roster_rows(connection)
    for row in rows:
        calculated_age = age_on_date(row.get("birth_date"))
        if calculated_age is not None:
            row["swimmer_age"] = calculated_age
        row["age_group"] = coach_age_band_for_age(row.get("swimmer_age")) or "Unknown age"
        source_url = str(row.get("swimmer_url") or "")
        if source_url.startswith("manual://"):
            row["source"] = "Manual"
        elif source_url.startswith("roster-import://"):
            row["source"] = "Roster file"
        elif source_url.startswith("identity://hy3/"):
            row["source"] = "Results file"
        else:
            row["source"] = "Results"
        row["identity_status"] = "Complete" if row.get("usaswimming_id") else "Needs identity review"
    return rows


def _validated_roster_form(form: Any) -> dict[str, Any]:
    first_name = str(form.get("first_name") or "").strip()
    last_name = str(form.get("last_name") or "").strip()
    preferred_name = str(form.get("preferred_name") or "").strip()
    gender = str(form.get("gender") or "").strip().upper()
    birth_date = str(form.get("birth_date") or "").strip()
    usaswimming_id = "".join(str(form.get("usaswimming_id") or "").split()).upper()
    if not first_name or not last_name:
        raise ValueError("Enter the swimmer's first and last name.")
    if gender not in {"F", "M"}:
        raise ValueError("Choose the swimmer's gender.")
    swimmer_age = None
    if birth_date:
        swimmer_age = age_on_date(birth_date)
        if swimmer_age is None or swimmer_age < 0 or swimmer_age > 120:
            raise ValueError("Choose a valid birth date.")
    display_name = f"{preferred_name or first_name} {last_name}".strip()
    return {
        "first_name": first_name,
        "last_name": last_name,
        "preferred_name": preferred_name,
        "gender": gender,
        "birth_date": birth_date or None,
        "usaswimming_id": usaswimming_id or None,
        "swimmer_age": swimmer_age,
        "display_name": display_name,
    }


def _ensure_unique_identity(connection: sqlite3.Connection, values: dict[str, Any], *, exclude_swimmer_id: int | None = None) -> None:
    for row in list_roster_rows(connection):
        if exclude_swimmer_id is not None and int(row["swimmer_id"]) == exclude_swimmer_id:
            continue
        if values["usaswimming_id"] and str(row.get("usaswimming_id") or "") == values["usaswimming_id"]:
            raise ValueError("That USA Swimming ID already belongs to another swimmer.")
        same_name = normalized_name(str(row.get("name") or "")) == normalized_name(values["display_name"])
        same_gender = str(row.get("gender") or "") == values["gender"]
        existing_birth_date = str(row.get("birth_date") or "")
        same_birth_date = not values["birth_date"] or not existing_birth_date or existing_birth_date == values["birth_date"]
        if same_name and same_gender and same_birth_date:
            raise ValueError("A swimmer with the same name and identity details already exists.")


def create_manual_swimmer(connection: sqlite3.Connection, form: Any, *, timestamp: str) -> int:
    values = _validated_roster_form(form)
    _ensure_unique_identity(connection, values)
    return create_manual_swimmer_row(
        connection,
        **values,
        source_key=uuid4().hex,
        timestamp=timestamp,
    )


def update_roster_swimmer(connection: sqlite3.Connection, swimmer_id: int, form: Any, *, timestamp: str) -> bool:
    values = _validated_roster_form(form)
    _ensure_unique_identity(connection, values, exclude_swimmer_id=swimmer_id)
    return update_roster_swimmer_row(connection, swimmer_id, **values, timestamp=timestamp)


def delete_roster_swimmer(
    connection: sqlite3.Connection,
    swimmer_id: int,
    *,
    hy3_connection: sqlite3.Connection,
) -> bool:
    clear_hy3_swimmer_links(hy3_connection, swimmer_id)
    return delete_roster_swimmer_row(connection, swimmer_id)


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
    age_groups: tuple[str, ...] = (),
    compute_status_fn: Callable[..., str],
    age_group_for_age_fn: Callable[[int | None], str | None],
) -> list[dict[str, Any]]:
    rows = fetch_swimmer_summary_rows(connection, search=search, gender=gender)

    selected_age_groups = tuple(dict.fromkeys(age_groups or ((age_group,) if age_group else ())))
    summaries: list[dict[str, Any]] = []
    for summary in rows:
        summary["courses"] = sorted(filter(None, (summary.get("courses") or "").split(",")))
        summary["status"] = compute_status_fn(result_count=summary["result_count"], last_error=summary["last_error"])
        if summary["status"] == "error":
            continue
        summary["age_group"] = age_group_for_age_fn(summary.get("swimmer_age"))
        if selected_age_groups and not age_matches_any_group(summary.get("swimmer_age"), selected_age_groups):
            continue
        summaries.append(summary)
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
    if swimmer["status"] == "error":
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
