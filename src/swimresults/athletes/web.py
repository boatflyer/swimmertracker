from __future__ import annotations


from flask import Flask, Response, render_template, request, g


from swimresults.access.context import effective_auth_role
from swimresults.platform.request_db import get_results_db
from swimresults.meets.repository import meet_page_key

from swimresults.athletes.rosters.service import current_season_defaults


from swimresults.shared.constants import AGE_GROUPS


from swimresults.athletes.profiles.service import roster_seasons


def register_athlete_results_routes(app: Flask, *, csrf_enabled: bool = True) -> None:
    @app.get("/team-results/swimmers")
    @app.get("/results")
    def results_page() -> str:
        auth_role = effective_auth_role()
        if (
            auth_role == "parent"
            and g.get("parent_permissions", {}).get("scope") != "results_page"
        ):
            return Response("Forbidden", status=403)
        season_defaults = current_season_defaults()
        options = roster_seasons(get_results_db())
        default_key = f"{season_defaults['season_id']}:{season_defaults['course_type']}"
        if default_key not in {
            f"{row['season_id']}:{row['course_type']}" for row in options
        }:
            options.insert(
                0,
                {
                    "season_id": season_defaults["season_id"],
                    "course_type": season_defaults["course_type"],
                    "course_type_label": season_defaults["course_type_label"],
                    "label": season_defaults["season_label"],
                },
            )
        return render_template(
            "index.html",
            context_meet={
                "id": request.args.get("planned_meet_id", type=int),
                "public_id": meet_page_key(
                    get_results_db(), request.args.get("planned_meet_id", type=int)
                ),
            }
            if request.args.get("planned_meet_id", type=int)
            else None,
            roster_season_options=[
                {**row, "value": f"{row['season_id']}:{row['course_type']}"}
                for row in options
            ],
            default_roster_season_key=default_key,
            age_groups=AGE_GROUPS,
        )
