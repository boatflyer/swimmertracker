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
    payload["can_view"] = access.can_manage_meets and bool(payload["course"])
    payload["can_edit"] = payload["can_view"] and not payload["edit_error"]
    if not access.can_manage_meets:
        payload["edit_error"] = (
            "Your account does not have permission to edit meet entries."
        )
    return payload


def save_entry_changes(connection, access, payload, *, actor, timestamp):
    from swimresults.meets.service import save_meet_entries
    from swimresults.shared.commands import CommandError

    changes = payload.get("changes")
    if not access.can_manage_meets:
        raise CommandError("forbidden", "Meet management access is required.", 403)
    if set(payload) != {"changes"} or not isinstance(changes, list) or not 1 <= len(changes) <= 10000:
        raise CommandError("invalid_entries", "Send between 1 and 10000 entry changes.")
    by_meet = {}
    for change in changes:
        if (
            not isinstance(change, dict)
            or set(change) != {"planned_meet_id", "swimmer_id", "event_key", "entered"}
            or type(change["planned_meet_id"]) is not int
            or not 0 < change["planned_meet_id"] < 2**63
            or type(change["swimmer_id"]) is not int
            or not isinstance(change["event_key"], str)
            or not isinstance(change["entered"], bool)
        ):
            raise CommandError("invalid_entries", "Invalid entry change.")
        pairs = by_meet.setdefault(change["planned_meet_id"], {})
        pair = (change["swimmer_id"], change["event_key"])
        if pair in pairs:
            raise CommandError("invalid_entries", "A cell can only be changed once.")
        pairs[pair] = change

    for meet_id, pairs in by_meet.items():
        sheet = scoped_meet_payload(connection, access, meet_id)
        if sheet is None:
            raise CommandError("not_found", "Meet not found.", 404)
        if not sheet["can_edit"]:
            raise CommandError("forbidden", sheet["edit_error"], 403)
        try:
            save_meet_entries(
                connection, sheet, list(pairs.values()), actor=actor,
                updated_at=timestamp, changed_only=True,
            )
        except ValueError as error:
            raise CommandError("invalid_entries", str(error)) from error
    return {"saved": len(changes), "planned_meet_ids": sorted(by_meet)}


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
