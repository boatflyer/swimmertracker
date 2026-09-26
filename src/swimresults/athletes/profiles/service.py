from __future__ import annotations


import sqlite3

from datetime import date
from typing import Any

from uuid import uuid4

from swimresults.shared.championship_calendar import (
    contexts_for_age_groups,
    group_metadata,
)

from swimresults.shared.constants import AGE_GROUPS

from swimresults.shared.name_utils import person_name_sort_key

from swimresults.shared.season import (
    course_type_label,
    is_course_season_available,
    roster_season_label,
)

from swimresults.shared.time_utils import age_on_date, coach_age_band_for_age

from swimresults.athletes.rosters.repository import (
    fetch_season_roster,
    list_known_season_rosters,
    upsert_roster_member,
)

from swimresults.athletes.rosters.service import (
    current_course_type,
    current_season_id,
)


from swimresults.imports.service import normalized_name

from swimresults.athletes.profiles.repository import (
    list_identity_rows,
    create_manual_swimmer_row,
    list_roster_rows,
    update_roster_swimmer_row,
)


def roster_swimmers(
    connection: sqlite3.Connection,
    *,
    season_id: int | None = None,
    course_type: str | None = None,
) -> list[dict[str, Any]]:
    selected_season_id = current_season_id() if season_id is None else int(season_id)
    selected_course_type = (
        current_course_type() if course_type is None else str(course_type)
    )
    configured = fetch_season_roster(
        connection, selected_season_id, selected_course_type
    )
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
        eligibility_age = (
            row.get("roster_swimmer_age") if not is_current else calculated_age
        )
        if eligibility_age is None:
            eligibility_age = (
                calculated_age if calculated_age is not None else imported_age
            )
        if eligibility_age is None or int(eligibility_age) < 0:
            continue
        if is_current:
            if calculated_age is not None:
                row["swimmer_age"] = calculated_age
            metadata = group_metadata(
                row.get("birth_date"), imported_age, display_contexts
            )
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
                    "current_groups": []
                    if historical_group == "Unknown age"
                    else [historical_group],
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
    rows = [
        row
        for row in list_known_season_rosters(connection)
        if is_course_season_available(
            int(row["season_id"]), str(row["course_type"]), as_of=date.today()
        )
    ]
    return [
        {
            "season_id": int(row["season_id"]),
            "course_type": str(row["course_type"]),
            "course_type_label": course_type_label(str(row["course_type"])),
            "label": roster_season_label(
                int(row["season_id"]), str(row["course_type"])
            ),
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


def _ensure_unique_identity(
    connection: sqlite3.Connection,
    values: dict[str, Any],
    *,
    exclude_swimmer_id: int | None = None,
) -> None:
    for row in list_identity_rows(connection):
        if (
            exclude_swimmer_id is not None
            and int(row["swimmer_id"]) == exclude_swimmer_id
        ):
            continue
        same_name = normalized_name(str(row.get("name") or "")) == normalized_name(
            values["display_name"]
        )
        same_gender = str(row.get("gender") or "") == values["gender"]
        existing_birth_date = str(row.get("birth_date") or "")
        same_birth_date = (
            not existing_birth_date or existing_birth_date == values["birth_date"]
        )
        if row.get("is_archived"):
            if (
                values["usaswimming_id"]
                and str(row.get("usaswimming_id") or "") == values["usaswimming_id"]
            ) or (same_name and same_gender and same_birth_date):
                raise ValueError(
                    "An archived swimmer must be restored by an owner from Archive before re-adding them."
                )
            continue
        if (
            values["usaswimming_id"]
            and str(row.get("usaswimming_id") or "") == values["usaswimming_id"]
        ):
            raise ValueError("That USA Swimming ID already belongs to another swimmer.")
        if same_name and same_gender and same_birth_date:
            raise ValueError(
                "A swimmer with the same name and identity details already exists."
            )


def create_manual_swimmer(
    connection: sqlite3.Connection, form: Any, *, timestamp: str
) -> int:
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


def update_roster_swimmer(
    connection: sqlite3.Connection, swimmer_id: int, form: Any, *, timestamp: str
) -> bool:
    values = _validated_roster_form(form)
    _ensure_unique_identity(connection, values, exclude_swimmer_id=swimmer_id)
    return update_roster_swimmer_row(
        connection, swimmer_id, **values, timestamp=timestamp
    )
