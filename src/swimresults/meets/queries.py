from swimresults.shared.commands import CommandError


from swimresults.meets.application import scoped_meet_payload


def spreadsheet_meet_data(connection, arguments, access):
    planned_meet_id = int(arguments["planned_meet_id"])
    payload = scoped_meet_payload(
        connection,
        access,
        planned_meet_id,
        gender=arguments.get("gender", ""),
        age_groups=tuple(dict.fromkeys(arguments.getlist("age_group"))),
    )
    if payload is None:
        raise CommandError("query_failed", "That planned meet could not be found.", 404)
    return payload
