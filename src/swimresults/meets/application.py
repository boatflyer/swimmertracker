from typing import Any

from swimresults.shared.constants import AGE_GROUPS, NATIONAL_AGE_GROUPS

from swimresults.meets.service import build_meet_entry_sheet


age_groups_available = {*AGE_GROUPS, *NATIONAL_AGE_GROUPS}


def scoped_meet_payload(
    connection,
    access,
    planned_meet_id: int,
    *,
    gender: str = "",
    age_groups: tuple[str, ...] = (),
) -> dict[str, Any] | None:
    scope = access.coach_scope
    allowed_age_group = ""
    if scope:
        allowed_gender = str(scope.get("allowed_gender") or "")
        allowed_age_group = str(scope.get("allowed_age_group") or "")
        gender = allowed_gender or gender
        if allowed_age_group:
            age_groups = (allowed_age_group,)
    normalized_gender = gender if gender in {"M", "F"} else ""
    normalized_age_groups = tuple(
        dict.fromkeys(group for group in age_groups if group in age_groups_available)
    )
    payload = build_meet_entry_sheet(
        connection, planned_meet_id, gender=normalized_gender,
        age_groups=() if allowed_age_group else normalized_age_groups,
        allowed_age_group=allowed_age_group,
    )
    if payload is None:
        return None
    payload["filters"] = {
        "gender": normalized_gender,
        "age_groups": list(normalized_age_groups),
    }
    payload["can_edit"] = access.can_manage_meets and bool(payload.get("course"))
    if not access.can_manage_meets:
        payload["edit_error"] = (
            "Your account does not have permission to edit meet entries."
        )
    return payload


def save_entries(connection, access, meet_id, payload, *, actor, timestamp):
    from swimresults.shared.commands import CommandError
    from swimresults.meets.service import save_meet_entries

    entries = payload.get("entries")
    groups = payload.get("age_groups", [])
    gender = payload.get("gender", "")
    if (
        set(payload) - {"entries", "age_groups", "gender"}
        or not isinstance(entries, list)
        or len(entries) > 10000
        or any(not isinstance(e, dict) for e in entries)
    ):
        raise CommandError(
            "invalid_entries", "entries must be a list of entry objects."
        )
    if (
        not isinstance(groups, list)
        or any(not isinstance(g, str) for g in groups)
        or not isinstance(gender, str)
        or gender not in {"", "M", "F"}
    ):
        raise CommandError("invalid_filters", "Choose valid gender and age groups.")
    sheet = scoped_meet_payload(
        connection, access, meet_id, gender=gender, age_groups=tuple(groups)
    )
    if sheet is None:
        raise CommandError("not_found", "Meet not found.", 404)
    if not sheet["can_edit"]:
        raise CommandError(
            "forbidden",
            sheet.get("edit_error") or "Meet entries cannot be edited.",
            403,
        )
    try:
        return {
            "saved": save_meet_entries(
                connection,
                sheet,
                entries,
                updated_at=timestamp,
                actor=actor,
            )
        }
    except ValueError as error:
        raise CommandError("invalid_entries", str(error)) from error
