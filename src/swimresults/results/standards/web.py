from flask import render_template, request
from datetime import date

from swimresults.results.standards import repository
from swimresults.shared.season import meet_season_id_for_date, season_year_label
from swimresults.shared.standard_applicability import MAX_STANDARD_SEASON, MIN_STANDARD_SEASON, StandardApplicability

from swimresults.admin.audit.service import record_audit_event
from swimresults.api.access import AccessContext
from swimresults.api.commands import execute_once
from swimresults.api.http import idempotency_key, json_command, success
from swimresults.platform.request_db import get_results_db
from swimresults.results.standards.service import (
    individual_event_catalog,
    save_standard_set,
    standard_set_detail,
)
from swimresults.shared.standard_tables import (
    STANDARD_COURSES,
    ACHIEVEMENT_COLORS,
    AchievementAppearance,
    standard_age_sort_key,
)
from swimresults.shared.constants import AGE_GROUPS
from swimresults.shared.color_palette import workspace_color_palette


def register_standard_routes(app, *, csrf_enabled=True):
    @app.get("/manage/standards/new")
    def standard_set_new():
        copy_from = request.args.get("copy_from")
        source = standard_set_detail(get_results_db(), copy_from) if copy_from else None
        return editor(None, source=source)

    @app.get("/manage/standards/<standard_set_id>")
    def standard_set_view(standard_set_id):
        return editor(standard_set_detail(get_results_db(), standard_set_id))

    def editor(item, *, source=None):
        current_season = meet_season_id_for_date(date.today())
        history = []
        if item:
            for revision in repository.revision_summaries(get_results_db(), item["standard_set_id"]):
                history.append({**revision, "applicability_label": StandardApplicability.from_value(revision).label})
        return render_template(
            "standards.html",
            season_options=[{"value": value, "label": season_year_label(value)} for value in range(MIN_STANDARD_SEASON, MAX_STANDARD_SEASON + 1)],
            standard_editor={
                "standard": item,
                "new_version": bool(source and request.args.get("new_version") == "1"),
                "current_season": current_season,
                "history": history,
                "copy_source": source,
                "age_groups": sorted(
                    {
                        *AGE_GROUPS,
                        *(
                            tab["age_group"]
                            for tab in (item or source or {}).get("tables", [])
                        ),
                    },
                    key=standard_age_sort_key,
                ),
                "courses": STANDARD_COURSES,
                "appearance_defaults": {
                    label: AchievementAppearance.for_label(label).as_dict()
                    for label in (
                        *ACHIEVEMENT_COLORS,
                        "Regional",
                        "Regionals",
                        "State",
                        "Age Groups",
                        "Championships",
                        "",
                    )
                },
                "palette": [
                    {"label": label, "color": color}
                    for label, color in ACHIEVEMENT_COLORS.items()
                ],
                "color_grid": workspace_color_palette(),
                "events": {
                    course: individual_event_catalog(course)
                    for course in STANDARD_COURSES
                },
            },
        )

    @app.post("/api/v1/standard-sets")
    def standard_set_create():
        return command(None, "save")

    @app.route("/api/v1/standard-sets/<standard_set_id>", methods=["PUT"])
    def standard_set_update(standard_set_id):
        return command(standard_set_id, "save")

    @app.route("/api/v1/standard-sets/<standard_set_id>", methods=["PATCH"])
    def standard_set_apply(standard_set_id):
        return command(standard_set_id, "apply")

    @app.route("/api/v1/standard-sets/<standard_set_id>", methods=["DELETE"])
    def standard_set_delete(standard_set_id):
        return command(standard_set_id, "delete")

    def command(standard_set_id, action):
        payload = json_command(csrf_enabled=csrf_enabled)
        access = AccessContext.from_request()
        data = execute_once(
            get_results_db(),
            club_id=access.club_id,
            principal=f"{access.role}:{access.principal_id}",
            command=f"standards.{action}:{standard_set_id or 'new'}",
            key=idempotency_key(),
            payload=payload,
            execute=lambda: save_standard_set(
                get_results_db(),
                payload,
                standard_set_id=standard_set_id,
                action=action,
                actor=f"{access.role}:{access.principal_id}",
            ),
            after_commit=lambda result: record_audit_event(
                f"standards.{action}", "Club standards updated.", category="results", metadata=result,
            ),
        )
        return success(data, 201 if standard_set_id is None else 200)
