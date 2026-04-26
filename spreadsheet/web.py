from __future__ import annotations

from typing import Any, Callable

from flask import Flask, g, jsonify, render_template, request

from infra.request_db import get_results_db
from shared.constants import SPREADSHEET_COURSE_OPTIONS


def register_spreadsheet_routes(
    app: Flask,
    *,
    age_groups: tuple[str, ...],
    parent_share_scope_spreadsheet_group: str,
    season_label_fn: Callable[[int | str | None], str],
    available_seasons_fn: Callable[[Any], list[dict[str, Any]]],
    build_spreadsheet_payload_fn: Callable[..., dict[str, Any]],
) -> None:
    @app.get("/spreadsheet")
    def spreadsheet() -> str:
        return render_template("spreadsheet.html")

    @app.get("/api/spreadsheet/options")
    def spreadsheet_options() -> Any:
        connection = get_results_db()
        parent_permissions = getattr(g, "parent_permissions", None)
        coach_scope = getattr(g, "coach_scope", None)
        if parent_permissions and parent_permissions["scope"] == parent_share_scope_spreadsheet_group:
            response = jsonify(
                {
                    "seasons": [
                        {
                            "id": parent_permissions["allowed_season_id"],
                            "label": season_label_fn(parent_permissions["allowed_season_id"]),
                        }
                    ],
                    "genders": [
                        {
                            "value": parent_permissions["allowed_gender"],
                            "label": "Male" if parent_permissions["allowed_gender"] == "M" else "Female",
                        }
                    ],
                    "age_groups": [parent_permissions["allowed_age_group"]],
                    "courses": list(SPREADSHEET_COURSE_OPTIONS),
                }
            )
        elif coach_scope:
            allowed_gender = str(coach_scope.get("allowed_gender") or "")
            allowed_age_group = str(coach_scope.get("allowed_age_group") or "")
            genders = [{"value": "M", "label": "Male"}, {"value": "F", "label": "Female"}]
            if allowed_gender in {"M", "F"}:
                genders = [
                    {
                        "value": allowed_gender,
                        "label": "Male" if allowed_gender == "M" else "Female",
                    }
                ]
            groups = [allowed_age_group] if allowed_age_group in age_groups else list(age_groups)
            response = jsonify(
                {
                    "seasons": available_seasons_fn(connection),
                    "genders": genders,
                    "age_groups": groups,
                    "courses": list(SPREADSHEET_COURSE_OPTIONS),
                }
            )
        else:
            response = jsonify(
                {
                    "seasons": available_seasons_fn(connection),
                    "genders": [{"value": "M", "label": "Male"}, {"value": "F", "label": "Female"}],
                    "age_groups": age_groups,
                    "courses": list(SPREADSHEET_COURSE_OPTIONS),
                }
            )
        response.cache_control.public = True
        response.cache_control.max_age = 3600
        return response

    @app.get("/api/spreadsheet")
    def spreadsheet_data() -> Any:
        parent_permissions = getattr(g, "parent_permissions", None)
        coach_scope = getattr(g, "coach_scope", None)
        season_id = request.args.get("season_id", "")
        gender = request.args.get("gender", "")
        age_group = request.args.get("age_group", "")
        course = request.args.get("course", "")
        if parent_permissions and parent_permissions["scope"] == parent_share_scope_spreadsheet_group:
            season_id = str(parent_permissions["allowed_season_id"])
            gender = parent_permissions["allowed_gender"]
            age_group = parent_permissions["allowed_age_group"]
        if coach_scope:
            gender = str(coach_scope.get("allowed_gender") or "") or gender
            age_group = str(coach_scope.get("allowed_age_group") or "") or age_group
        payload = build_spreadsheet_payload_fn(
            get_results_db(),
            season_id=season_id,
            gender=gender,
            age_group=age_group,
            course=course,
        )
        return jsonify(payload)
