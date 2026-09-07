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
    list_known_season_rosters,
    list_season_members,
    upsert_roster_member,
)
from seasonal_roster.service import current_course_type, current_season_id, remove_current_roster_swimmers
from standards.service import classify_illinois_qualifiers, classify_standard

from imports.service import normalized_name

from .repository import (
    fetch_available_season_ids,
    fetch_swimmer_detail_results,
    fetch_swimmer_detail_swimmer_row,
    fetch_swimmer_result_meets,
    fetch_swimmer_result_seasons,
    fetch_swimmer_summary_rows,
    create_manual_swimmer_row,
    list_roster_rows,
    update_roster_swimmer_row,
)


logger = logging.getLogger(__name__)


def _selected_roster_scope(season_key: str) -> tuple[int | None, str | None]:
    season_id, separator, selected_course_type = str(season_key).partition(":")
    if not separator or not season_id.isdigit() or selected_course_type not in {"short", "long"}:
        return None, None
    return int(season_id), selected_course_type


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
    if configured is None:
        return []
    rows = list_roster_rows(
        connection,
        season_id=selected_season_id,
        course_type=selected_course_type,
        include_archived=not is_current,
    )
    display_contexts = contexts_for_age_groups(AGE_GROUPS)
    prepared: list[dict[str, Any]] = []
    for row in rows:
        imported_age = row.get("swimmer_age")
        calculated_age = age_on_date(row.get("birth_date"))
        eligibility_age = row.get("roster_swimmer_age") if not is_current else calculated_age
        if eligibility_age is None:
            eligibility_age = calculated_age if calculated_age is not None else imported_age
        if eligibility_age is None or int(eligibility_age) < 0:
            continue
        if is_current:
            if calculated_age is not None:
                row["swimmer_age"] = calculated_age
            metadata = group_metadata(row.get("birth_date"), imported_age, display_contexts)
            row.update(metadata)
            row["age_group"] = (
                metadata["current_groups"][0]
                if metadata["current_groups"]
                else coach_age_band_for_age(row.get("swimmer_age")) or "Unknown age"
            )
        else:
            historical_age = int(eligibility_age)
            historical_group = coach_age_band_for_age(historical_age) or "Unknown age"
            row["swimmer_age"] = historical_age
            row.update(
                {
                    "current_groups": [] if historical_group == "Unknown age" else [historical_group],
                    "group_age": historical_age,
                    "group_basis_date": None,
                    "group_basis_kind": "roster_eligibility_age",
                    "group_basis_source": None,
                }
            )
            row["age_group"] = historical_group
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
    prepared.sort(key=lambda row: person_name_sort_key(row.get("name")))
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
    roster = fetch_season_roster(connection, current_season_id(), current_course_type())
    if roster is None:
        raise ValueError("Set up the current season before adding swimmers.")
    values = _validated_roster_form(form)
    _ensure_unique_identity(connection, values)
    swimmer_id = create_manual_swimmer_row(
        connection,
        **values,
        source_key=uuid4().hex,
        timestamp=timestamp,
    )
    upsert_roster_member(
        connection,
        team_roster_id=int(roster["team_roster_id"]),
        swimmer_id=swimmer_id,
        eligibility_age=int(values["swimmer_age"]),
        timestamp=timestamp,
        actor="manual",
    )
    connection.commit()
    return swimmer_id


def update_roster_swimmer(connection: sqlite3.Connection, swimmer_id: int, form: Any, *, timestamp: str) -> bool:
    values = _validated_roster_form(form)
    _ensure_unique_identity(connection, values, exclude_swimmer_id=swimmer_id)
    return update_roster_swimmer_row(connection, swimmer_id, **values, timestamp=timestamp)


def remove_roster_swimmers(connection: sqlite3.Connection, swimmer_ids: set[int]) -> set[int]:
    return remove_current_roster_swimmers(connection, swimmer_ids)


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
    season_key: str = "",
) -> list[dict[str, Any]]:
    selected_age_groups = tuple(dict.fromkeys(age_groups or ((age_group,) if age_group else ())))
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
    )
    historical_age_by_id: dict[int, int] = {}
    if (
        selected_season_id is not None
        and selected_course_type is not None
        and (selected_season_id, selected_course_type) != (current_season_id(), current_course_type())
    ):
        historical_age_by_id = {
            int(row["swimmer_id"]): int(row["eligibility_age"])
            for row in list_season_members(connection, selected_season_id, selected_course_type)
            if row.get("eligibility_age") is not None
        }
    summaries: list[dict[str, Any]] = []
    for summary in rows:
        historical_age = historical_age_by_id.get(int(summary["swimmer_id"]))
        if historical_age is not None:
            if historical_age < 0:
                continue
            summary["swimmer_age"] = historical_age
            summary["_birth_date"] = None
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
    classify_standard_fn: Callable[[dict[str, Any], str], dict[str, Any]] = classify_standard,
    classify_illinois_qualifiers_fn: Callable[[dict[str, Any], str], dict[str, Any]] = classify_illinois_qualifiers,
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
    )
    if swimmer is None:
        logger.info("swimmer detail not found swimmer_id=%s", swimmer_id)
        return None
    if (
        roster_season_id is not None
        and roster_course_type is not None
        and (roster_season_id, roster_course_type) != (current_season_id(), current_course_type())
    ):
        membership = next(
            (
                row
                for row in list_season_members(connection, roster_season_id, roster_course_type)
                if int(row["swimmer_id"]) == int(swimmer_id)
            ),
            None,
        )
        if membership and membership.get("eligibility_age") is not None:
            historical_age = int(membership["eligibility_age"])
            if historical_age < 0:
                return None
            swimmer["swimmer_age"] = historical_age
            swimmer["_birth_date"] = None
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
            "label": roster_season_label(int(row["season_id"]), str(row["course_type"])),
        }
        for row in fetch_swimmer_result_seasons(connection, swimmer_id)
    ]
    available_meets = fetch_swimmer_result_meets(
        connection,
        swimmer_id,
        season_id=selected_season_id,
        course_type=selected_course_type,
    )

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

    swimmer["standards_age"] = selected_age
    for result in results:
        from shared.time_utils import age_group_for_age
        swim_year = 1996 + int(result["season_id"]) + 1 if result.get("season_id") is not None else None
        historical_contexts = contexts_for_age_groups(AGE_GROUPS, course=result.get("event_course"), cycle_year=swim_year) if swim_year else selected_contexts
        result["history_age_group"] = age_group_for_age(standards_age_for_contexts(
            result.get("_birth_date") or swimmer.get("_birth_date"), result.get("swimmer_age"), historical_contexts))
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
