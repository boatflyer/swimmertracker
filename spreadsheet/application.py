from typing import Any
from shared.constants import AGE_GROUPS, NATIONAL_AGE_GROUPS
from shared.time_utils import age_matches_group
from shared.season import course_label, roster_season_label, season_course_sort_key
from seasonal_roster.service import current_season_defaults
from meets.service import build_meet_entry_sheet
from .repository import fetch_spreadsheet_season_courses

age_groups_available = {*AGE_GROUPS, *NATIONAL_AGE_GROUPS}

def scoped_meet_payload(
    connection, access, planned_meet_id: int,
    *,
    gender: str = "",
    age_groups: tuple[str, ...] = (),
) -> dict[str, Any] | None:
    payload = build_meet_entry_sheet(connection, planned_meet_id)
    if payload is None:
        return None
    scope = access.coach_scope
    if scope:
        allowed_gender = str(scope.get("allowed_gender") or "")
        allowed_age_group = str(scope.get("allowed_age_group") or "")
        gender = allowed_gender or gender
        if allowed_age_group:
            age_groups = (allowed_age_group,)
    normalized_gender = gender if gender in {"M", "F"} else ""
    normalized_age_groups = tuple(dict.fromkeys(group for group in age_groups if group in age_groups_available))
    payload["swimmers"] = [
        swimmer
        for swimmer in payload["swimmers"]
        if (not normalized_gender or swimmer.get("gender") == normalized_gender)
        and (
            not normalized_age_groups
            or any(age_matches_group(swimmer.get("swimmer_age"), group) for group in normalized_age_groups)
        )
    ]
    allowed_ids = {int(swimmer["swimmer_id"]) for swimmer in payload["swimmers"]}
    payload["entries"] = [entry for entry in payload["entries"] if int(entry["swimmer_id"]) in allowed_ids]
    payload["filters"] = {"gender": normalized_gender, "age_groups": list(normalized_age_groups)}
    payload["can_edit"] = access.can_manage_meets and bool(payload.get("course"))
    if not access.can_manage_meets:
        payload["edit_error"] = "Your account does not have permission to edit meet entries."
    return payload


def season_options(connection: Any, *, allowed_season_id: int | None = None) -> list[dict[str, Any]]:
    defaults = current_season_defaults()
    pairs = {
        (int(row["season_id"]), str(row["course_code"]))
        for row in fetch_spreadsheet_season_courses(connection)
    }
    pairs.add(
        (
            int(defaults["season_id"]),
            "Y" if defaults["course_type"] == "short" else "L",
        )
    )
    season_ids = {season_id for season_id, _course_code in pairs}
    pairs.update(
        (season_id, course_code)
        for season_id in season_ids
        for course_code in ("Y", "L")
    )
    if allowed_season_id is not None:
        pairs = {pair for pair in pairs if pair[0] == allowed_season_id}
    labels = [roster_season_label(season_id, course_code) for season_id, course_code in pairs]
    duplicate_labels = {label for label in labels if labels.count(label) > 1}
    return [
        {
            "id": f"{season_id}:{course_code}",
            "season_id": season_id,
            "course": course_code,
            "label": (
                f"{roster_season_label(season_id, course_code)} · {course_label(course_code)}"
                if roster_season_label(season_id, course_code) in duplicate_labels
                else roster_season_label(season_id, course_code)
            ),
        }
        for season_id, course_code in sorted(
            pairs,
            key=lambda item: season_course_sort_key(item[0], item[1]),
        )
    ]


def default_season_key(options: list[dict[str, Any]]) -> str:
    defaults = current_season_defaults()
    requested = f"{defaults['season_id']}:{'Y' if defaults['course_type'] == 'short' else 'L'}"
    if any(str(option["id"]) == requested for option in options):
        return requested
    return str(options[0]["id"]) if options else ""


def save_program(connection, access, meet_id, payload):
    from shared.commands import CommandError
    from meets.service import save_meet_events
    if not access.can_manage_meets or access.gender or access.age_group:
        raise CommandError('forbidden','Scoped coaches cannot change the meet-wide event program.',403)
    keys=payload.get('event_keys')
    if set(payload)-{'event_keys'} or not isinstance(keys,list) or len(keys)>500 or any(not isinstance(k,str) for k in keys):
        raise CommandError('invalid_events','event_keys must be a list of event names.')
    try:
        return {'saved':save_meet_events(connection,meet_id,keys)}
    except ValueError as error:
        raise CommandError('invalid_events',str(error)) from error


def save_entries(connection, access, meet_id, payload, *, actor, timestamp):
    from shared.commands import CommandError
    from meets.service import save_meet_entries
    entries=payload.get('entries')
    groups=payload.get('age_groups',[])
    gender=payload.get('gender','')
    if set(payload)-{'entries','age_groups','gender'} or not isinstance(entries,list) or len(entries)>10000 or any(not isinstance(e,dict) for e in entries):
        raise CommandError('invalid_entries','entries must be a list of entry objects.')
    if not isinstance(groups,list) or any(not isinstance(g,str) for g in groups) or not isinstance(gender,str) or gender not in {'','M','F'}:
        raise CommandError('invalid_filters','Choose valid gender and age groups.')
    sheet=scoped_meet_payload(connection,access,meet_id,gender=gender,age_groups=tuple(groups))
    if sheet is None:
        raise CommandError('not_found','Meet not found.',404)
    if not sheet['can_edit']:
        raise CommandError('forbidden',sheet.get('edit_error') or 'Meet entries cannot be edited.',403)
    try:
        return {'saved':save_meet_entries(connection,meet_id,entries,updated_at=timestamp,actor=actor,
                                         visible_swimmer_ids={int(s['swimmer_id']) for s in sheet['swimmers']})}
    except ValueError as error:
        raise CommandError('invalid_entries',str(error)) from error
