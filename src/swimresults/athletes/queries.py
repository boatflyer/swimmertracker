from swimresults.shared.commands import CommandError

from swimresults.shared.championship_calendar import contexts_for_age_groups


from swimresults.athletes.service import fetch_swimmer_summaries, fetch_swimmer_detail


def swimmers(connection, arguments, access):
    gender = arguments.get("gender", "")
    selected_age_groups = tuple(dict.fromkeys(arguments.getlist("age_group")))
    payload = fetch_swimmer_summaries(
        connection,
        search=arguments.get("search", ""),
        gender=gender,
        age_groups=selected_age_groups,
        season_key=arguments.get("roster_key", ""),
        meet_ids=tuple(dict.fromkeys(arguments.getlist("meet_id", type=int))),
    )
    return {"swimmers": payload}


def swimmer_detail(connection, arguments, access):
    swimmer_id = int(arguments["swimmer_id"])
    detail_age_groups = tuple(dict.fromkeys(arguments.getlist("age_group")))
    payload = fetch_swimmer_detail(
        connection,
        swimmer_id,
        event_search=arguments.get("event_search", ""),
        roster_key=arguments.get("roster_key", ""),
        season_key=arguments.get("season_key", ""),
        meet_ids=tuple(dict.fromkeys(arguments.getlist("meet_id", type=int))),
        pb_only=arguments.get("pb_only", "").lower() in {"1", "true", "yes", "on"},
        age_contexts=contexts_for_age_groups(detail_age_groups),
    )
    if payload is None:
        raise CommandError("query_failed", "Swimmer not found", 404)
    swimmer = payload.get("swimmer") or {}
    if (access.gender and swimmer.get("gender") != access.gender) or (
        access.age_group
        and access.age_group not in (swimmer.get("current_groups") or [])
    ):
        raise CommandError("query_failed", "Swimmer not found", 404)
    if "history" in arguments.get("include", "").split(","):
        from swimresults.athletes.history import build_history_projection

        payload["history"] = build_history_projection(
            payload,
            event_name=arguments.get("event_name", ""),
            course=arguments.get("course", ""),
        )
    payload["swimmer"].pop("standards_age", None)
    return payload


def roster_ages(connection, arguments, access):
    from swimresults.athletes.profiles.ages.repository import roster_current_ages
    from swimresults.shared.ages import age_day
    from swimresults.shared.season import is_course_season_available
    season, separator, course = str(arguments.get('roster_key', '')).partition(':')
    if not separator or not season.isdigit() or course not in {'short', 'long'} or not is_course_season_available(int(season), course):
        raise CommandError('invalid_roster', 'Choose an available seasonal roster.', 400)
    day = age_day().isoformat()
    rows = roster_current_ages(connection, int(season), course, gender=access.gender, age_group=access.age_group)
    fresh = True
    for row in rows:
        due = row.pop('next_age_refresh_on')
        row['age_fresh'] = due is None or due > day
        fresh = fresh and row['age_fresh']
    return {'swimmers': rows, 'age_day': day, 'age_fresh': fresh}
