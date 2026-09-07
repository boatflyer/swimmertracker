from swimresults.shared.commands import CommandError


from swimresults.results.relays.service import build_relay_payload


def relays_data(connection, arguments, access):
    season_key = arguments.get("season", "").strip()
    gender = arguments.get("gender", "").strip()
    age_group = arguments.get("age_group", "").strip()
    relay_type = arguments.get("relay_type", "").strip()
    if (
        not season_key
        or gender not in {"M", "F"}
        or (not age_group)
        or (not relay_type)
    ):
        raise CommandError(
            "query_failed",
            "season, gender, age_group, and relay_type are required",
            400,
        )
    season_id_text, separator, course = season_key.partition(":")
    try:
        season_id = int(season_id_text)
    except ValueError:
        raise CommandError("query_failed", "Choose a valid season.", 400)
    if separator != ":" or course not in {"Y", "S", "L"}:
        raise CommandError("query_failed", "Choose a valid season.", 400)
    try:
        payload = build_relay_payload(
            connection,
            season_id=season_id,
            gender=gender,
            age_group=age_group,
            relay_type=relay_type,
            course=course,
        )
    except ValueError as error:
        raise CommandError("query_failed", str(error), 400)
    return payload
