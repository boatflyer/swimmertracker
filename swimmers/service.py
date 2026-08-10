from __future__ import annotations

import logging
import sqlite3
from typing import Any, Callable
from uuid import uuid4

from shared.championship_calendar import (
    AgeGroupContext,
    contexts_for_age_groups,
    group_metadata,
    standards_age_for_contexts,
)
from shared.constants import AGE_GROUPS
from shared.name_utils import person_name_sort_key
from shared.season import course_type_label, roster_season_label
from shared.time_utils import age_on_date, coach_age_band_for_age, compute_status, season_label
from seasonal_roster.repository import (
    fetch_season_roster,
    list_fallback_last_season_members,
    list_known_season_rosters,
    upsert_roster_member,
)
from seasonal_roster.service import (
    archive_swimmer,
    archive_swimmers,
    current_course_type,
    current_season_id,
)
from standards.service import classify_illinois_qualifiers, classify_standard

from imports.service import normalized_name

from .repository import (
    fetch_available_season_ids,
    fetch_swimmer_available_courses,
    fetch_swimmer_available_seasons,
    fetch_swimmer_detail_results,
    fetch_swimmer_detail_swimmer_row,
    fetch_swimmer_summary_rows,
    create_manual_swimmer_row,
    list_roster_rows,
    update_roster_swimmer_row,
)


logger = logging.getLogger(__name__)


def roster_swimmers(
    connection: sqlite3.Connection,
    *,
    season_id: int | None = None,
    course_type: str | None = None,
) -> list[dict[str, Any]]:
    selected_season_id = current_season_id() if season_id is None else int(season_id)
    selected_course_type = current_course_type() if course_type is None else str(course_type)
    configured = fetch_season_roster(connection, selected_season_id, selected_course_type)
    is_current = (
        selected_season_id == current_season_id()
        and selected_course_type == current_course_type()
    )
    rows = (
        list_roster_rows(
            connection,
            season_id=selected_season_id,
            course_type=selected_course_type,
            include_archived=not is_current,
        )
        if configured is not None
        else list_fallback_last_season_members(connection)
    )
    display_contexts = contexts_for_age_groups(AGE_GROUPS)
    prepared: list[dict[str, Any]] = []
    for row in rows:
        imported_age = row.get("swimmer_age")
        calculated_age = age_on_date(row.get("birth_date"))
        eligibility_age = row.get("roster_swimmer_age") if not is_current else calculated_age
        if eligibility_age is None:
            eligibility_age = calculated_age if calculated_age is not None else imported_age
        if eligibility_age is not None and (int(eligibility_age) < 0 or int(eligibility_age) > 18):
            continue
        if calculated_age is not None:
            row["swimmer_age"] = calculated_age
        metadata = group_metadata(row.get("birth_date"), imported_age, display_contexts)
        row.update(metadata)
        row["age_group"] = (
            metadata["current_groups"][0]
            if metadata["current_groups"]
            else coach_age_band_for_age(row.get("swimmer_age")) or "Unknown age"
        )
        source_url = str(row.get("swimmer_url") or "")
        if source_url.startswith("manual://"):
            row["source"] = "Manual"
        elif source_url.startswith("roster-import://"):
            row["source"] = "Roster file"
        elif source_url.startswith("identity://hy3/"):
            row["source"] = "Results file"
        else:
            row["source"] = "Results"
        row["identity_status"] = (
            "Complete"
            if row.get("first_name")
            and row.get("last_name")
            and row.get("birth_date")
            and row.get("gender") in {"F", "M"}
            and row.get("usaswimming_id")
            else "Needs identity review"
        )
        prepared.append(row)
    prepared.sort(
        key=lambda row: (
            row["identity_status"] == "Complete",
            person_name_sort_key(row.get("name")),
        )
    )
    return prepared


def roster_seasons(connection: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = list_known_season_rosters(connection)
    return [
        {
            "season_id": int(row["season_id"]),
            "course_type": str(row["course_type"]),
            "course_type_label": course_type_label(str(row["course_type"])),
            "label": roster_season_label(int(row["season_id"]), str(row["course_type"])),
        }
        for row in rows
    ]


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
    if not birth_date:
        raise ValueError("Date of birth is required.")
    swimmer_age = age_on_date(birth_date)
    if swimmer_age is None or swimmer_age < 0:
        raise ValueError("Choose a valid birth date.")
    if swimmer_age > 18:
        raise ValueError("Roster swimmers must be 18 or younger.")
    if not usaswimming_id:
        raise ValueError("USA Swimming ID is required.")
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
    rows = connection.execute(
        """
        SELECT s.swimmer_id, s.name, s.gender, s.usaswimming_id,
               p.birth_date,
               EXISTS (
                   SELECT 1
                   FROM team_roster_members archive_member
                   JOIN team_rosters archive_roster
                     ON archive_roster.team_roster_id = archive_member.team_roster_id
                   WHERE archive_roster.roster_kind = 'archive'
                     AND archive_member.swimmer_id = s.swimmer_id
               ) AS is_archived
        FROM swimmers s
        LEFT JOIN swimmer_identity_profiles p ON p.swimmer_id = s.swimmer_id
        WHERE s.last_error IS NULL
        """
    ).fetchall()
    for row in (dict(item) for item in rows):
        if exclude_swimmer_id is not None and int(row["swimmer_id"]) == exclude_swimmer_id:
            continue
        same_name = normalized_name(str(row.get("name") or "")) == normalized_name(values["display_name"])
        same_gender = str(row.get("gender") or "") == values["gender"]
        existing_birth_date = str(row.get("birth_date") or "")
        same_birth_date = not existing_birth_date or existing_birth_date == values["birth_date"]
        if row.get("is_archived"):
            if (
                values["usaswimming_id"]
                and str(row.get("usaswimming_id") or "") == values["usaswimming_id"]
            ) or (same_name and same_gender and same_birth_date):
                raise ValueError("An archived swimmer must be restored by an owner from Archive before re-adding them.")
            continue
        if values["usaswimming_id"] and str(row.get("usaswimming_id") or "") == values["usaswimming_id"]:
            raise ValueError("That USA Swimming ID already belongs to another swimmer.")
        if same_name and same_gender and same_birth_date:
            raise ValueError("A swimmer with the same name and identity details already exists.")


def create_manual_swimmer(connection: sqlite3.Connection, form: Any, *, timestamp: str) -> int:
    values = _validated_roster_form(form)
    _ensure_unique_identity(connection, values)
    swimmer_id = create_manual_swimmer_row(
        connection,
        **values,
        source_key=uuid4().hex,
        timestamp=timestamp,
    )
    roster = fetch_season_roster(connection, current_season_id(), current_course_type())
    if roster is not None:
        upsert_roster_member(
            connection,
            team_roster_id=int(roster["team_roster_id"]),
            swimmer_id=swimmer_id,
            timestamp=timestamp,
            actor="manual",
        )
        connection.commit()
    return swimmer_id


def update_roster_swimmer(connection: sqlite3.Connection, swimmer_id: int, form: Any, *, timestamp: str) -> bool:
    values = _validated_roster_form(form)
    _ensure_unique_identity(connection, values, exclude_swimmer_id=swimmer_id)
    return update_roster_swimmer_row(connection, swimmer_id, **values, timestamp=timestamp)


def archive_roster_swimmer(
    connection: sqlite3.Connection,
    swimmer_id: int,
    *,
    actor: str,
    timestamp: str,
) -> bool:
    return archive_swimmer(
        connection,
        swimmer_id,
        actor=actor,
        timestamp=timestamp,
    )


def archive_roster_swimmers(
    connection: sqlite3.Connection,
    swimmer_ids: set[int],
    *,
    actor: str,
    timestamp: str,
) -> set[int]:
    return archive_swimmers(
        connection,
        swimmer_ids,
        actor=actor,
        timestamp=timestamp,
    )


def available_seasons(
    connection: sqlite3.Connection,
    *,
    season_label_fn: Callable[[int | str | None], str] = season_label,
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
    compute_status_fn: Callable[..., str] = compute_status,
    age_group_for_age_fn: Callable[[int | None], str | None] = coach_age_band_for_age,
    age_contexts: tuple[AgeGroupContext, ...] = (),
) -> list[dict[str, Any]]:
    selected_age_groups = tuple(dict.fromkeys(age_groups or ((age_group,) if age_group else ())))
    selected_contexts = age_contexts or contexts_for_age_groups(selected_age_groups)
    display_contexts = selected_contexts or contexts_for_age_groups(AGE_GROUPS)
    rows = fetch_swimmer_summary_rows(
        connection,
        search=search,
        gender=gender,
        age_contexts=selected_contexts,
    )
    summaries: list[dict[str, Any]] = []
    for summary in rows:
        summary["courses"] = sorted(filter(None, (summary.get("courses") or "").split(",")))
        summary["status"] = compute_status_fn(result_count=summary["result_count"], last_error=summary["last_error"])
        if summary["status"] == "error":
            continue
        metadata = group_metadata(summary.get("_birth_date"), summary.get("swimmer_age"), display_contexts)
        current_groups = list(metadata["current_groups"])
        if selected_age_groups and not set(selected_age_groups).intersection(current_groups):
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
    compute_status_fn: Callable[..., str] = compute_status,
    age_group_for_age_fn: Callable[[int | None], str | None] = coach_age_band_for_age,
    classify_standard_fn: Callable[[dict[str, Any], str], dict[str, Any]] = classify_standard,
    classify_illinois_qualifiers_fn: Callable[[dict[str, Any], str], dict[str, Any]] = classify_illinois_qualifiers,
    age_contexts: tuple[AgeGroupContext, ...] = (),
) -> dict[str, Any] | None:
    swimmer = fetch_swimmer_detail_swimmer_row(connection, swimmer_id)
    if swimmer is None:
        logger.info("swimmer detail not found swimmer_id=%s", swimmer_id)
        return None

    selected_contexts = age_contexts or contexts_for_age_groups(AGE_GROUPS)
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
    metadata = group_metadata(swimmer.get("_birth_date"), swimmer.get("swimmer_age"), selected_contexts)
    current_groups = list(metadata["current_groups"])
    selected_age = standards_age_for_contexts(
        swimmer.get("_birth_date"),
        swimmer.get("swimmer_age"),
        selected_contexts,
    )
    swimmer["age_group"] = (
        current_groups[0]
        if current_groups
        else age_group_for_age_fn(selected_age)
    )
    if swimmer["status"] == "error":
        logger.info("swimmer detail unavailable swimmer_id=%s status=%s", swimmer_id, swimmer["status"])
        return None

    for result in results:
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
        if age_contexts:
            result.update(result_metadata)
        result.pop("_birth_date", None)

    if age_contexts:
        swimmer.update(metadata)
    swimmer.pop("_birth_date", None)

    return {
        "swimmer": swimmer,
        "results": results,
        "available_courses": available_courses,
        "available_seasons": available_seasons,
        "available_age_groups": AGE_GROUPS,
    }
