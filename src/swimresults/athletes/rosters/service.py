from __future__ import annotations
from swimresults.athletes.profiles.repository import (
    list_identity_rows,
    save_season_identity_profile,
)
from swimresults.shared.athlete_scope import roster_scope_allows
from swimresults.shared.commands import CommandError

import sqlite3
from datetime import UTC, date, datetime
from typing import Any, Iterable, Mapping

from swimresults.imports.service import normalized_name
from swimresults.shared.season import (
    course_type,
    course_type_label,
    current_course_season,
    is_course_season_available,
    previous_roster_season,
    roster_season_label,
    season_course_sort_key,
    season_year_label,
)
from swimresults.shared.time_utils import age_on_date
from swimresults.athletes.rosters.file import RosterMember

from swimresults.athletes.rosters.repository import (
    create_or_update_season_roster,
    ensure_archive_roster,
    fetch_archive_roster,
    fetch_archive_history,
    fetch_season_roster,
    fetch_swimmer_archive_status,
    list_archive_members,
    list_archivable_swimmer_ids,
    list_current_season_members,
    list_known_season_rosters,
    list_roster_member_ids,
    list_season_members,
    remove_roster_member,
    upsert_roster_member,
)


class ArchivedIdentityError(ValueError):
    pass


def current_season_id(reference_date: date | None = None) -> int:
    return current_course_season(reference_date or date.today()).season_id


def current_course_type(reference_date: date | None = None) -> str:
    return current_course_season(reference_date or date.today()).course_type


def current_season_defaults(reference_date: date | None = None) -> dict[str, Any]:
    reference = reference_date or date.today()
    selected = current_course_season(reference)
    return {
        "season_id": selected.season_id,
        "season_year_label": season_year_label(selected.season_id),
        "course_type": selected.course_type,
        "course_type_label": course_type_label(selected.course_type),
        "season_label": selected.label,
    }


def _previous_available_roster(
    connection: sqlite3.Connection,
    season_id: int,
    selected_course_type: str,
) -> dict[str, Any] | None:
    previous_id, previous_course_type = previous_roster_season(
        season_id, selected_course_type
    )
    previous = fetch_season_roster(connection, previous_id, previous_course_type)
    if previous is not None:
        return previous
    target_order = (int(season_id), 0 if selected_course_type == "short" else 1)
    earlier_rosters = [
        row
        for row in list_known_season_rosters(connection)
        if (int(row["season_id"]), 0 if row["course_type"] == "short" else 1)
        < target_order
    ]
    if not earlier_rosters:
        return None
    return max(
        earlier_rosters,
        key=lambda row: (
            int(row["season_id"]),
            0 if row["course_type"] == "short" else 1,
        ),
    )


def season_setup_context(
    connection: sqlite3.Connection,
    *,
    season_id: int | None = None,
    source_season_id: int | None = None,
    course_type_value: str | None = None,
    source_course_type: str | None = None,
) -> dict[str, Any]:
    defaults = current_season_defaults()
    target_id = int(season_id if season_id is not None else defaults["season_id"])
    selected_course_type = (
        course_type(course_type_value or defaults["course_type"])
        or defaults["course_type"]
    )
    configured = fetch_season_roster(connection, target_id, selected_course_type)
    known_rosters = [
        row
        for row in list_known_season_rosters(connection)
        if is_course_season_available(
            int(row["season_id"]), str(row["course_type"])
        )
    ]
    previous_id, previous_course_type = previous_roster_season(
        target_id, selected_course_type
    )
    source_id = int(source_season_id) if source_season_id is not None else previous_id
    selected_source_course_type = (
        course_type(source_course_type or previous_course_type) or previous_course_type
    )
    if source_season_id is None:
        latest = _previous_available_roster(connection, target_id, selected_course_type)
        if latest is not None:
            source_id = int(latest["season_id"])
            selected_source_course_type = str(latest["course_type"])
    source_roster = fetch_season_roster(
        connection, source_id, selected_source_course_type
    )
    if source_roster is not None:
        source_members = list_season_members(
            connection, source_id, selected_source_course_type
        )
    else:
        source_members = []
    known_year_ids = {
        target_id,
        source_id,
        *(int(row["season_id"]) for row in known_rosters),
    }
    return {
        **defaults,
        "season_id": target_id,
        "season_year_label": season_year_label(target_id),
        "season_label": roster_season_label(target_id, selected_course_type),
        "course_type": selected_course_type,
        "course_type_label": course_type_label(selected_course_type),
        "configured": configured,
        "can_copy": bool(known_rosters),
        "known_seasons": [
            {"id": value, "label": season_year_label(value)}
            for value in sorted(known_year_ids, reverse=True)
        ],
        "known_rosters": [
            {
                "season_id": int(row["season_id"]),
                "course_type": str(row["course_type"]),
                "label": roster_season_label(
                    int(row["season_id"]), str(row["course_type"])
                ),
            }
            for row in sorted(
                known_rosters,
                key=lambda row: season_course_sort_key(
                    int(row["season_id"]), str(row["course_type"])
                ),
            )
        ],
        "source_season_id": source_id,
        "source_course_type": selected_source_course_type,
        "source_season_label": roster_season_label(
            source_id, selected_source_course_type
        ),
        "source_members": source_members,
        "current_members": list_current_season_members(
            connection,
            season_id=target_id,
            course_type=selected_course_type,
        ),
        "course_types": [
            {"value": "long", "label": "Long Course"},
            {"value": "short", "label": "Short Course"},
        ],
    }


def _strict_identity_values(values: Mapping[str, Any]) -> dict[str, Any]:
    first_name = str(values.get("first_name") or "").strip()
    last_name = str(values.get("last_name") or "").strip()
    birth_date = str(values.get("birth_date") or values.get("birthday") or "").strip()
    gender = str(values.get("gender") or "").strip().upper()
    usaswimming_id = "".join(
        str(values.get("usaswimming_id") or values.get("id_card_number") or "").split()
    ).upper()
    if (
        not first_name
        or not last_name
        or not birth_date
        or gender not in {"F", "M"}
        or not usaswimming_id
    ):
        raise ValueError(
            "Every swimmer needs First Name, Last Name, DOB, Gender, and USA Swimming ID."
        )
    parsed_birth_date = age_on_date(birth_date)
    try:
        date.fromisoformat(birth_date)
    except ValueError as exc:
        raise ValueError("Every swimmer must have a valid date of birth.") from exc
    if parsed_birth_date is None or parsed_birth_date < 0:
        raise ValueError("Every swimmer must have a valid date of birth.")
    preferred_name = str(values.get("preferred_name") or "").strip()
    return {
        "first_name": first_name,
        "last_name": last_name,
        "preferred_name": preferred_name,
        "birth_date": birth_date,
        "gender": gender,
        "usaswimming_id": usaswimming_id,
        "display_name": f"{preferred_name or first_name} {last_name}".strip(),
        "swimmer_age": parsed_birth_date,
    }


def _identity_matches(row: Mapping[str, Any], values: Mapping[str, Any]) -> bool:
    existing_first = str(row.get("first_name") or "")
    existing_last = str(row.get("last_name") or "")
    existing_name = str(row.get("name") or "")
    full_name = f"{values['first_name']} {values['last_name']}"
    normalized_existing = (
        normalized_name(f"{existing_first} {existing_last}")
        if existing_first and existing_last
        else normalized_name(existing_name)
    )
    return (
        normalized_existing == normalized_name(full_name)
        and (not row.get("gender") or str(row.get("gender")) == values["gender"])
        and (
            not row.get("birth_date")
            or str(row.get("birth_date")) == values["birth_date"]
        )
    )


def _resolve_existing_swimmer(
    connection: sqlite3.Connection,
    values: Mapping[str, Any],
    *,
    seen_ids: set[str],
    allow_archived: bool = False,
) -> int | None:
    if values["usaswimming_id"] in seen_ids:
        raise ValueError(
            f"USA Swimming ID {values['usaswimming_id']} appears more than once in the roster."
        )
    seen_ids.add(str(values["usaswimming_id"]))
    rows = list_identity_rows(connection)
    by_id = [
        row
        for row in rows
        if str(row.get("usaswimming_id") or "") == values["usaswimming_id"]
    ]
    if len(by_id) > 1:
        raise ValueError(
            f"USA Swimming ID {values['usaswimming_id']} belongs to conflicting swimmer records."
        )
    if by_id:
        row = by_id[0]
        if row.get("is_archived") and not allow_archived:
            raise ArchivedIdentityError(
                "An archived swimmer must be restored by an owner from Archive before re-adding them."
            )
        if not _identity_matches(row, values):
            raise ValueError(
                f"USA Swimming ID {values['usaswimming_id']} conflicts with the existing swimmer identity."
            )
        return int(row["swimmer_id"])

    candidates = [
        row
        for row in rows
        if not row.get("is_archived") and _identity_matches(row, values)
    ]
    if len(candidates) > 1:
        raise ValueError(
            f"The roster identity for {values['display_name']} is ambiguous; add the correct USA Swimming ID."
        )
    if candidates:
        row = candidates[0]
        if row.get("usaswimming_id"):
            raise ValueError(
                f"The identity for {values['display_name']} conflicts with another USA Swimming ID."
            )
        return int(row["swimmer_id"])
    archived_matches = [
        row for row in rows if row.get("is_archived") and _identity_matches(row, values)
    ]
    if archived_matches:
        if not allow_archived:
            raise ArchivedIdentityError(
                "An archived swimmer must be restored by an owner from Archive before re-adding them."
            )
        if len(archived_matches) > 1:
            raise ValueError(
                f"The archived roster identity for {values['display_name']} is ambiguous; use the existing USA Swimming ID."
            )
        row = archived_matches[0]
        if row.get("usaswimming_id"):
            raise ValueError(
                f"The identity for {values['display_name']} conflicts with another USA Swimming ID."
            )
        raise ArchivedIdentityError(
            "An archived swimmer without a matching USA Swimming ID must be restored by an owner before re-adding them."
        )
    return None


def _mapping_from_member(member: RosterMember) -> dict[str, Any]:
    return {
        "first_name": member.first_name,
        "last_name": member.last_name,
        "preferred_name": "",
        "birth_date": member.birthday,
        "gender": member.gender,
        "usaswimming_id": member.id_card_number,
    }


def _mapping_from_existing_row(row: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "first_name": row.get("first_name"),
        "last_name": row.get("last_name"),
        "preferred_name": row.get("preferred_name"),
        "birth_date": row.get("birth_date"),
        "gender": row.get("gender"),
        "usaswimming_id": row.get("usaswimming_id"),
    }


def save_current_season(
    connection: sqlite3.Connection,
    *,
    season_id: int,
    course_type_value: str,
    actor: str,
    mode: str,
    source_season_id: int | None = None,
    source_course_type: str | None = None,
    upload_members: Iterable[RosterMember] = (),
    retained_swimmer_ids: Iterable[int] = (),
    additions: Iterable[Mapping[str, Any]] = (),
    timestamp: str | None = None,
    preview: bool = False,
    expected_impact: dict | None = None,
) -> dict[str, Any]:
    normalized_course_type = course_type(course_type_value)
    if normalized_course_type is None:
        raise ValueError("Choose Short Course or Long Course for the season.")
    current = current_course_season(date.today())
    if (int(season_id), normalized_course_type) != (
        current.season_id,
        current.course_type,
    ):
        raise ValueError("Only the current course season roster can be changed.")
    if mode not in {"upload", "copy", "edit", "correction"}:
        raise ValueError("Choose a roster setup method.")
    now = timestamp or datetime.now(UTC).isoformat()
    existing_roster = fetch_season_roster(
        connection, int(season_id), normalized_course_type
    )
    if mode == "edit" and existing_roster is None:
        raise ValueError("The current season has not been set up yet.")
    if mode == "correction" and existing_roster is None:
        raise ValueError(
            "Set up the current season before uploading a roster correction."
        )
    if mode in {"upload", "copy"} and existing_roster is not None:
        raise ValueError(
            "The season ID is immutable after setup; edit the current season instead."
        )

    current_ids = (
        list_roster_member_ids(connection, int(existing_roster["team_roster_id"]))
        if existing_roster is not None
        else set()
    )

    connection.execute("BEGIN IMMEDIATE")
    try:
        roster_id = create_or_update_season_roster(
            connection,
            season_id=int(season_id),
            course_type=normalized_course_type,
            timestamp=now,
            actor=actor,
        )
        archive = fetch_archive_roster(connection)
        selected_ids: set[int] = set()
        eligibility_ages: dict[int, int] = {}
        seen_ids: set[str] = set()
        created = 0
        updated = 0
        restored = 0

        if mode in {"upload", "correction"}:
            members = list(upload_members)
            if not members:
                raise ValueError("The roster file does not contain any swimmer rows.")
            for member in members:
                if not member.is_swimmer:
                    raise ValueError(
                        f"Roster row {member.source_row} is missing a required swimmer identity field."
                    )
                values = _strict_identity_values(_mapping_from_member(member))
                swimmer_id = _resolve_existing_swimmer(
                    connection,
                    values,
                    seen_ids=seen_ids,
                    allow_archived=mode == "correction",
                )
                if swimmer_id is None:
                    created += 1
                else:
                    if mode == "correction" and fetch_swimmer_archive_status(
                        connection, swimmer_id
                    ):
                        restored += 1
                    updated += 1
                selected_id = save_season_identity_profile(
                    connection, values, swimmer_id=swimmer_id, timestamp=now
                )
                selected_ids.add(selected_id)
                eligibility_ages[selected_id] = int(values["swimmer_age"])
        else:
            if mode == "copy":
                previous_id, previous_course_type = previous_roster_season(
                    int(season_id), normalized_course_type
                )
                source_id = int(
                    source_season_id if source_season_id is not None else previous_id
                )
                selected_source_course_type = course_type(
                    source_course_type or previous_course_type
                )
                if selected_source_course_type is None:
                    raise ValueError("Choose a valid roster to copy.")
                source_roster = fetch_season_roster(
                    connection, source_id, selected_source_course_type
                )
                if source_roster is None:
                    raise ValueError("Choose a roster that has already been set up.")
                source_ids = list_roster_member_ids(
                    connection, int(source_roster["team_roster_id"])
                )
            else:
                source_ids = current_ids
            requested_ids = {int(value) for value in retained_swimmer_ids}
            if not requested_ids.issubset(source_ids):
                raise ValueError("The selected roster contains an invalid swimmer.")
            identity_rows = {
                int(row["swimmer_id"]): row for row in list_identity_rows(connection)
            }
            for swimmer_id in requested_ids:
                if fetch_swimmer_archive_status(connection, swimmer_id):
                    raise ArchivedIdentityError(
                        "An archived swimmer must be restored by an owner from Archive before re-adding them."
                    )
                row = identity_rows.get(swimmer_id)
                if row is None:
                    raise ValueError("The selected roster contains an invalid swimmer.")
                values = _strict_identity_values(_mapping_from_existing_row(row))
                eligibility_ages[swimmer_id] = int(values["swimmer_age"])
            selected_ids.update(requested_ids)
            for raw_values in additions:
                if not any(str(value or "").strip() for value in raw_values.values()):
                    continue
                values = _strict_identity_values(raw_values)
                swimmer_id = _resolve_existing_swimmer(
                    connection, values, seen_ids=seen_ids
                )
                if swimmer_id is None:
                    created += 1
                else:
                    updated += 1
                selected_id = save_season_identity_profile(
                    connection, values, swimmer_id=swimmer_id, timestamp=now
                )
                selected_ids.add(selected_id)
                eligibility_ages[selected_id] = int(values["swimmer_age"])

        for swimmer_id in current_ids - selected_ids:
            remove_roster_member(
                connection,
                team_roster_id=roster_id,
                swimmer_id=swimmer_id,
            )
        for swimmer_id in selected_ids:
            if archive is not None:
                remove_roster_member(
                    connection,
                    team_roster_id=int(archive["team_roster_id"]),
                    swimmer_id=swimmer_id,
                )
            upsert_roster_member(
                connection,
                team_roster_id=roster_id,
                swimmer_id=swimmer_id,
                eligibility_age=eligibility_ages.get(swimmer_id),
                timestamp=now,
                actor=actor,
            )
        impact = {
            "selected": sorted(selected_ids),
            "removed": sorted(current_ids - selected_ids),
            "created": created, "updated": updated, "restored": restored,
        }
        if expected_impact is not None and impact != expected_impact:
            raise ValueError("The roster changed since review. Upload again to review the current changes.")
        if preview:
            connection.rollback()
        else:
            connection.commit()
    except Exception:
        connection.rollback()
        raise
    return {
        "season_id": int(season_id),
        "season_label": roster_season_label(season_id, normalized_course_type),
        "course_type": normalized_course_type,
        "course_type_label": course_type_label(normalized_course_type),
        "active_count": len(selected_ids),
        "retained": len(current_ids & selected_ids),
        "created": created,
        "updated": updated,
        "restored": restored,
        "removed": len(current_ids - selected_ids),
        **({"impact": impact} if preview else {}),
    }



def remove_current_roster_swimmers(
    connection: sqlite3.Connection,
    swimmer_ids: Iterable[int],
    *,
    scope: dict | None = None,
) -> set[int]:
    requested_ids = {int(value) for value in swimmer_ids}
    if not requested_ids:
        return set()
    connection.execute("BEGIN IMMEDIATE")
    try:
        season_id, course_type = current_season_id(), current_course_type()
        roster = fetch_season_roster(connection, season_id, course_type)
        members = {
            int(row["swimmer_id"]): row
            for row in list_season_members(connection, season_id, course_type)
        }
        if roster is None or not requested_ids.issubset(members):
            raise CommandError(
                "not_found", "One or more swimmers are not in the current roster.", 404
            )
        for swimmer_id in requested_ids:
            row = members[swimmer_id]
            age = age_on_date(row.get("birth_date"))
            if age is None:
                age = row.get("swimmer_age")
            if age is None or int(age) < 0:
                raise CommandError("not_found", "Swimmer not found.", 404)
            if not roster_scope_allows(row, scope, fallback_age=row.get("swimmer_age")):
                raise CommandError(
                    "forbidden",
                    "That swimmer is outside your assigned roster scope.",
                    403,
                )
        for swimmer_id in requested_ids:
            remove_roster_member(
                connection,
                team_roster_id=int(roster["team_roster_id"]),
                swimmer_id=swimmer_id,
            )
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    return requested_ids


def add_meet_roster_members(
    connection: sqlite3.Connection,
    *,
    season_id: int,
    swimmer_ids_by_course_type: Mapping[str, Iterable[int]],
    actor: str,
    timestamp: str,
) -> dict[str, int]:
    added: dict[str, int] = {}
    for raw_course_type, raw_swimmer_ids in swimmer_ids_by_course_type.items():
        selected_course_type = course_type(raw_course_type)
        if selected_course_type is None:
            continue
        swimmer_ids = {int(value) for value in raw_swimmer_ids}
        if not swimmer_ids:
            continue
        placeholders = ", ".join("?" for _ in swimmer_ids)
        eligible_rows = connection.execute(
            f"""
            SELECT swimmer_id, swimmer_age
            FROM swimmers
            WHERE swimmer_id IN ({placeholders})
              AND last_error IS NULL
              AND swimmer_age >= 0
            """,
            tuple(sorted(swimmer_ids)),
        ).fetchall()
        eligible_ages = {int(row[0]): int(row[1]) for row in eligible_rows}
        eligible_ids = set(eligible_ages)
        if not eligible_ids:
            continue
        roster_id = create_or_update_season_roster(
            connection,
            season_id=int(season_id),
            course_type=selected_course_type,
            timestamp=timestamp,
            actor=actor,
        )
        for swimmer_id in eligible_ids:
            upsert_roster_member(
                connection,
                team_roster_id=roster_id,
                swimmer_id=swimmer_id,
                eligibility_age=eligible_ages[swimmer_id],
                timestamp=timestamp,
                actor=actor,
            )
        added[selected_course_type] = len(eligible_ids)
    return added


def archive_swimmer(
    connection: sqlite3.Connection,
    swimmer_id: int,
    *,
    actor: str,
    current_season_id: int | None = None,
    current_course_type: str | None = None,
    timestamp: str | None = None,
) -> bool:
    return bool(
        archive_swimmers(
            connection,
            {int(swimmer_id)},
            actor=actor,
            current_season_id=current_season_id,
            current_course_type=current_course_type,
            timestamp=timestamp,
        )
    )


def archive_swimmers(
    connection: sqlite3.Connection,
    swimmer_ids: Iterable[int],
    *,
    actor: str,
    current_season_id: int | None = None,
    current_course_type: str | None = None,
    timestamp: str | None = None,
) -> set[int]:
    requested_ids = {int(value) for value in swimmer_ids}
    if not requested_ids:
        return set()
    now = timestamp or datetime.now(UTC).isoformat()
    current_id = current_season_id or current_season_id_for_today()
    selected_course_type = (
        course_type(current_course_type) or current_course_type_for_today()
    )
    connection.execute("BEGIN IMMEDIATE")
    try:
        if list_archivable_swimmer_ids(connection, requested_ids) != requested_ids:
            connection.rollback()
            return set()
        archive_id = ensure_archive_roster(connection, timestamp=now, actor=actor)
        current_roster = fetch_season_roster(
            connection, current_id, selected_course_type
        )
        for swimmer_id in requested_ids:
            if current_roster is not None:
                remove_roster_member(
                    connection,
                    team_roster_id=int(current_roster["team_roster_id"]),
                    swimmer_id=swimmer_id,
                )
            upsert_roster_member(
                connection,
                team_roster_id=archive_id,
                swimmer_id=swimmer_id,
                timestamp=now,
                actor=actor,
            )
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    return requested_ids


def current_season_id_for_today() -> int:
    return current_season_id()


def current_course_type_for_today() -> str:
    return current_course_type()


def restore_archived_swimmer(
    connection: sqlite3.Connection,
    swimmer_id: int,
    *,
    actor: str,
    timestamp: str | None = None,
) -> bool:
    now = timestamp or datetime.now(UTC).isoformat()
    connection.execute("BEGIN IMMEDIATE")
    try:
        archive = fetch_archive_roster(connection)
        if archive is None or not fetch_swimmer_archive_status(connection, swimmer_id):
            connection.rollback()
            return False
        remove_roster_member(
            connection,
            team_roster_id=int(archive["team_roster_id"]),
            swimmer_id=swimmer_id,
        )
        current = fetch_season_roster(
            connection, current_season_id(), current_course_type()
        )
        if current is not None:
            row = connection.execute(
                "SELECT swimmer_age FROM swimmers WHERE swimmer_id = ?",
                (int(swimmer_id),),
            ).fetchone()
            eligibility_age = (
                int(row[0])
                if row is not None and row[0] is not None and int(row[0]) >= 0
                else None
            )
            upsert_roster_member(
                connection,
                team_roster_id=int(current["team_roster_id"]),
                swimmer_id=swimmer_id,
                eligibility_age=eligibility_age,
                timestamp=now,
                actor=actor,
            )
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    return True


def archive_rows(connection: sqlite3.Connection) -> list[dict[str, Any]]:
    return list_archive_members(connection)


def archive_history(
    connection: sqlite3.Connection, swimmer_id: int
) -> dict[str, Any] | None:
    return fetch_archive_history(connection, swimmer_id)
