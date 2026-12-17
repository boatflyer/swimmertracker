from swimresults.shared.commands import CommandError


from swimresults.shared.constants import (
    AGE_GROUPS,
    PARENT_SHARE_SCOPE_SPREADSHEET_GROUP,
)


from swimresults.results.groups.service import build_spreadsheet_payload

from swimresults.results.groups.options import season_options, default_season_key


def spreadsheet_options(connection, arguments, access):
    options = season_options(
        connection,
        allowed_season_id=access.season_id
        if access.family_scope == PARENT_SHARE_SCOPE_SPREADSHEET_GROUP
        else None,
    )
    genders = [{"value": "M", "label": "Male"}, {"value": "F", "label": "Female"}]
    if access.gender:
        genders = [row for row in genders if row["value"] == access.gender]
    return {
        "seasons": options,
        "genders": genders,
        "age_groups": [access.age_group] if access.age_group else list(AGE_GROUPS),
        "default_season": default_season_key(options),
    }


def spreadsheet_data(connection, arguments, access):
    edit_entries = arguments.get("edit_entries") == "1"
    if edit_entries and not access.can_manage_meets:
        raise CommandError("forbidden", "Meet management access is required.", 403)
    parent_permissions = access.parent_permissions
    season_id = arguments.get("season_id", "")
    gender = arguments.get("gender", "")
    selected_age_groups = tuple(dict.fromkeys(arguments.getlist("age_group")))
    course = arguments.get("course", "")
    season_key = arguments.get("season", "")
    if season_key:
        selected_season_id, separator, selected_course = season_key.partition(":")
        if separator:
            season_id = selected_season_id
            course = selected_course
    if (
        parent_permissions
        and parent_permissions["scope"] == PARENT_SHARE_SCOPE_SPREADSHEET_GROUP
    ):
        season_id = str(parent_permissions["allowed_season_id"])
    try:
        payload = build_spreadsheet_payload(
            connection,
            season_id=season_id,
            gender=gender,
            age_groups=selected_age_groups,
            course=course,
            edit_entries=edit_entries,
            entry_roster=arguments.get("entry_roster", "") if edit_entries else "",
        )
    except ValueError as error:
        raise CommandError("query_failed", str(error), 400)
    return payload
