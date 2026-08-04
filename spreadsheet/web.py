from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Callable

from flask import Flask, Response, g, jsonify, render_template, request, session
from werkzeug.utils import secure_filename

from auditlog.service import record_audit_event
from exports.service import (
    render_current_view_csv,
    render_current_view_xlsx,
    render_meet_entries_csv,
    render_meet_entries_xlsx,
)
from infra.request_db import get_results_db
from shared.constants import SPREADSHEET_COURSE_OPTIONS
from shared.time_utils import age_matches_group, coach_age_band_for_age
from shared.web_security import is_valid_csrf_request, request_json_object


def available_age_groups_for_results(
    connection: Any,
    *,
    age_groups: tuple[str, ...],
    gender: str = "",
) -> list[str]:
    params: list[Any] = []
    query = """
        SELECT DISTINCT s.swimmer_age
        FROM swimmers s
        JOIN results r ON r.swimmer_id = s.swimmer_id
        WHERE s.last_error IS NULL
          AND s.swimmer_age IS NOT NULL
    """
    if gender in {"M", "F"}:
        query += " AND s.gender = ?"
        params.append(gender)

    found = {
        coach_age_band_for_age(int(row["swimmer_age"]))
        for row in connection.execute(query, tuple(params)).fetchall()
        if row["swimmer_age"] is not None
    }
    ordered = [group for group in age_groups if group in found]
    return ordered or list(age_groups)


def register_spreadsheet_routes(
    app: Flask,
    *,
    age_groups: tuple[str, ...],
    parent_share_scope_spreadsheet_group: str,
    season_label_fn: Callable[[int | str | None], str],
    available_seasons_fn: Callable[[Any], list[dict[str, Any]]],
    build_spreadsheet_payload_fn: Callable[..., dict[str, Any]],
    list_planned_meets_fn: Callable[..., list[dict[str, Any]]],
    build_meet_entry_sheet_fn: Callable[..., dict[str, Any] | None],
    save_meet_events_fn: Callable[..., int],
    save_meet_entries_fn: Callable[..., int],
    csrf_enabled: bool = True,
) -> None:
    def actor_email() -> str:
        return str(session.get("coach_email") or session.get("admin_email") or "unknown")

    def unrestricted_meet_edit_allowed() -> bool:
        scope = getattr(g, "coach_scope", None)
        if not scope:
            return True
        return not scope.get("allowed_gender") and not scope.get("allowed_age_group")

    def scoped_meet_payload(planned_meet_id: int) -> dict[str, Any] | None:
        payload = build_meet_entry_sheet_fn(get_results_db(), planned_meet_id)
        if payload is None:
            return None
        scope = getattr(g, "coach_scope", None)
        if scope:
            allowed_gender = str(scope.get("allowed_gender") or "")
            allowed_age_group = str(scope.get("allowed_age_group") or "")
            payload["swimmers"] = [
                swimmer
                for swimmer in payload["swimmers"]
                if (not allowed_gender or swimmer.get("gender") == allowed_gender)
                and (not allowed_age_group or age_matches_group(swimmer.get("swimmer_age"), allowed_age_group))
            ]
            allowed_ids = {int(swimmer["swimmer_id"]) for swimmer in payload["swimmers"]}
            payload["entries"] = [entry for entry in payload["entries"] if int(entry["swimmer_id"]) in allowed_ids]
        return payload

    def download_response(data: bytes, *, filename: str, mimetype: str) -> Response:
        response = Response(data, mimetype=mimetype)
        response.headers["Content-Disposition"] = f'attachment; filename="{secure_filename(filename)}"'
        return response

    @app.get("/team-results/group-sheet")
    @app.get("/spreadsheet")
    def spreadsheet() -> str:
        return render_template(
            "spreadsheet.html",
            planned_meets=list_planned_meets_fn(get_results_db()) if session.get("auth_role") != "parent" else [],
            planned_meet_id=request.args.get("planned_meet_id", type=int),
        )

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
            groups = (
                [allowed_age_group]
                if allowed_age_group
                else available_age_groups_for_results(connection, age_groups=age_groups, gender=allowed_gender)
            )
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
                    "age_groups": available_age_groups_for_results(connection, age_groups=age_groups),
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
        selected_age_groups = tuple(dict.fromkeys(request.args.getlist("age_group")))
        course = request.args.get("course", "")
        if parent_permissions and parent_permissions["scope"] == parent_share_scope_spreadsheet_group:
            season_id = str(parent_permissions["allowed_season_id"])
            gender = parent_permissions["allowed_gender"]
            selected_age_groups = (parent_permissions["allowed_age_group"],)
        if coach_scope:
            gender = str(coach_scope.get("allowed_gender") or "") or gender
            allowed_age_group = str(coach_scope.get("allowed_age_group") or "")
            if allowed_age_group:
                selected_age_groups = (allowed_age_group,)
        try:
            payload = build_spreadsheet_payload_fn(
                get_results_db(),
                season_id=season_id,
                gender=gender,
                age_groups=selected_age_groups,
                course=course,
            )
        except ValueError as error:
            return jsonify({"error": str(error)}), 400
        return jsonify(payload)

    @app.get("/api/spreadsheet/meets/<int:planned_meet_id>")
    def spreadsheet_meet_data(planned_meet_id: int) -> Any:
        payload = scoped_meet_payload(planned_meet_id)
        if payload is None:
            return jsonify({"error": "That planned meet could not be found."}), 404
        payload["can_edit"] = unrestricted_meet_edit_allowed() and bool(
            (getattr(g, "coach_scope", None) or {}).get("can_manage_meets", True)
        )
        return jsonify(payload)

    @app.post("/api/spreadsheet/meets/<int:planned_meet_id>/events")
    def spreadsheet_meet_events_update(planned_meet_id: int) -> Any:
        if not is_valid_csrf_request(enabled=csrf_enabled):
            return jsonify({"error": "Invalid request token."}), 400
        if not unrestricted_meet_edit_allowed():
            return jsonify({"error": "Scoped coaches cannot change the meet-wide event program."}), 403
        payload = request_json_object()
        event_keys = payload.get("event_keys") if payload else None
        if not isinstance(event_keys, list) or any(not isinstance(key, str) for key in event_keys):
            return jsonify({"error": "event_keys must be a list of event names."}), 400
        try:
            count = save_meet_events_fn(get_results_db(), planned_meet_id, event_keys)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        record_audit_event(
            "meet.events_updated",
            f"Updated a planned meet event program with {count} events.",
            category="meet_planning",
            metadata={"planned_meet_id": planned_meet_id, "event_count": count},
        )
        return jsonify({"saved": count})

    @app.post("/spreadsheet/export/results/<format_name>")
    def spreadsheet_current_view_export(format_name: str) -> Response:
        if not is_valid_csrf_request(enabled=csrf_enabled):
            return Response("Invalid request token.", status=400)
        season_id = request.form.get("season_id", "")
        gender = request.form.get("gender", "")
        selected_age_groups = tuple(dict.fromkeys(request.form.getlist("age_group")))
        course = request.form.get("course", "")
        scope = getattr(g, "coach_scope", None)
        if scope:
            gender = str(scope.get("allowed_gender") or "") or gender
            allowed_age_group = str(scope.get("allowed_age_group") or "")
            if allowed_age_group:
                selected_age_groups = (allowed_age_group,)
        try:
            payload = build_spreadsheet_payload_fn(
                get_results_db(),
                season_id=season_id,
                gender=gender,
                age_groups=selected_age_groups,
                course=course,
            )
        except ValueError as exc:
            return Response(str(exc), status=400)
        age_label = "_".join(selected_age_groups)
        label = "-".join(filter(None, (str(payload["filters"].get("season_label") or ""), gender, age_label, course))) or "spreadsheet"
        if format_name == "xlsx":
            return download_response(
                render_current_view_xlsx(payload),
                filename=f"{label}.xlsx",
                mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        if format_name == "csv":
            return download_response(render_current_view_csv(payload), filename=f"{label}.csv", mimetype="text/csv")
        return Response("Unsupported export format.", status=400)

    @app.post("/spreadsheet/export/meet/<int:planned_meet_id>/<format_name>")
    def spreadsheet_meet_export(planned_meet_id: int, format_name: str) -> Response:
        if not is_valid_csrf_request(enabled=csrf_enabled):
            return Response("Invalid request token.", status=400)
        payload = scoped_meet_payload(planned_meet_id)
        if payload is None:
            return Response("That planned meet could not be found.", status=404)
        filename = str(payload["meet"].get("name") or "meet-entries")
        if format_name == "xlsx":
            return download_response(
                render_meet_entries_xlsx(payload),
                filename=f"{filename}-entries.xlsx",
                mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        if format_name == "csv":
            return download_response(
                render_meet_entries_csv(payload),
                filename=f"{filename}-entries.csv",
                mimetype="text/csv",
            )
        return Response("Unsupported export format.", status=400)

    @app.post("/api/spreadsheet/meets/<int:planned_meet_id>/entries")
    def spreadsheet_meet_entries_update(planned_meet_id: int) -> Any:
        if not is_valid_csrf_request(enabled=csrf_enabled):
            return jsonify({"error": "Invalid request token."}), 400
        if not unrestricted_meet_edit_allowed():
            return jsonify({"error": "Scoped coaches cannot replace meet-wide entries."}), 403
        payload = request_json_object()
        entries = payload.get("entries") if payload else None
        if not isinstance(entries, list) or any(not isinstance(entry, dict) for entry in entries):
            return jsonify({"error": "entries must be a list."}), 400
        try:
            count = save_meet_entries_fn(
                get_results_db(),
                planned_meet_id,
                entries,
                updated_at=datetime.now(UTC).isoformat(),
                actor=actor_email(),
            )
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        record_audit_event(
            "meet.entries_updated",
            f"Saved {count} planned meet entries.",
            category="meet_planning",
            metadata={"planned_meet_id": planned_meet_id, "entry_count": count},
        )
        return jsonify({"saved": count})
