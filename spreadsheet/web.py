from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from flask import Flask, Response, g, jsonify, render_template, request, session, url_for
from werkzeug.utils import secure_filename

from auditlog.service import record_audit_event
from exports.service import (
    build_export_sheets,
    render_csv_zip_export,
    render_current_view_csv,
    render_meet_entries_csv,
    render_meet_entries_xlsx,
    render_xlsx_export,
)
from infra.request_db import get_results_db
from shared.constants import (
    AGE_GROUPS,
    NATIONAL_AGE_GROUPS,
    PARENT_SHARE_SCOPE_SPREADSHEET_GROUP,
)
from shared.championship_calendar import contexts_for_age_groups, group_metadata
from shared.roster_scope import active_swimmer_filter_sql
from shared.season import course_label, roster_season_label, season_course_sort_key
from shared.time_utils import age_matches_group, coach_age_band_for_age
from shared.web_security import is_valid_csrf_request, request_json_object
from meets.repository import list_planned_meets
from meets.service import build_meet_entry_sheet, save_meet_entries, save_meet_events
from seasonal_roster.service import current_season_defaults
from .service import build_spreadsheet_payload
from .repository import fetch_spreadsheet_season_courses


def available_age_groups_for_results(
    connection: Any,
    *,
    age_groups: tuple[str, ...],
    gender: str = "",
) -> list[str]:
    params: list[Any] = []
    active_sql, active_params = active_swimmer_filter_sql(connection, "s.swimmer_id")
    query = """
        SELECT s.swimmer_age, p.birth_date AS _birth_date
        FROM swimmers s
        LEFT JOIN swimmer_identity_profiles p ON p.swimmer_id = s.swimmer_id
        WHERE s.last_error IS NULL
    """
    if gender in {"M", "F"}:
        query += " AND s.gender = ?"
        params.append(gender)
    query += f" AND {active_sql}"
    params.extend(active_params)

    contexts = contexts_for_age_groups(age_groups)
    found: set[str] = set()
    for row in connection.execute(query, tuple(params)).fetchall():
        metadata = group_metadata(row["_birth_date"], row["swimmer_age"], contexts)
        found.update(str(group) for group in metadata["current_groups"])
        if not metadata["current_groups"] and row["swimmer_age"] is not None:
            fallback = coach_age_band_for_age(int(row["swimmer_age"]))
            if fallback:
                found.add(fallback)
    ordered = [group for group in age_groups if group in found]
    return ordered or list(age_groups)


def register_spreadsheet_routes(
    app: Flask,
    *,
    csrf_enabled: bool = True,
) -> None:
    age_groups = AGE_GROUPS
    parent_share_scope_spreadsheet_group = PARENT_SHARE_SCOPE_SPREADSHEET_GROUP
    def actor_email() -> str:
        return str(session.get("coach_email") or session.get("admin_email") or "unknown")

    def unrestricted_meet_edit_allowed() -> bool:
        scope = getattr(g, "coach_scope", None)
        if not scope:
            return True
        return not scope.get("allowed_gender") and not scope.get("allowed_age_group")

    def meet_entry_edit_allowed() -> bool:
        if session.get("auth_role") not in {"coach", "admin", "owner"}:
            return False
        scope = getattr(g, "coach_scope", None)
        return not scope or bool(scope.get("can_manage_meets"))

    def scoped_meet_payload(
        planned_meet_id: int,
        *,
        gender: str = "",
        age_groups: tuple[str, ...] = (),
    ) -> dict[str, Any] | None:
        payload = build_meet_entry_sheet(get_results_db(), planned_meet_id)
        if payload is None:
            return None
        scope = getattr(g, "coach_scope", None)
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
        payload["can_edit"] = meet_entry_edit_allowed() and bool(payload.get("course"))
        if not meet_entry_edit_allowed():
            payload["edit_error"] = "Your account does not have permission to edit meet entries."
        return payload

    age_groups_available = {*age_groups, *NATIONAL_AGE_GROUPS}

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

    def download_response(data: bytes, *, filename: str, mimetype: str) -> Response:
        response = Response(data, mimetype=mimetype)
        response.headers["Content-Disposition"] = f'attachment; filename="{secure_filename(filename)}"'
        return response

    @app.get("/team-results/group-sheet")
    @app.get("/spreadsheet")
    def spreadsheet() -> str:
        connection = get_results_db()
        planned_meets = list_planned_meets(connection) if meet_entry_edit_allowed() else []
        planned_meet_id = request.args.get("planned_meet_id", type=int)
        selected_planned_meet = next(
            (meet for meet in planned_meets if int(meet["planned_meet_id"]) == planned_meet_id),
            None,
        )
        return render_template(
            "spreadsheet.html",
            planned_meets=planned_meets,
            planned_meet_id=planned_meet_id,
            selected_planned_meet=selected_planned_meet,
            entry_return_url=(
                url_for("planned_meet_detail", planned_meet_id=planned_meet_id)
                if selected_planned_meet is not None
                else ""
            ),
            can_edit_entries=meet_entry_edit_allowed(),
        )

    @app.get("/api/spreadsheet/options")
    def spreadsheet_options() -> Any:
        connection = get_results_db()
        parent_permissions = getattr(g, "parent_permissions", None)
        coach_scope = getattr(g, "coach_scope", None)
        options = season_options(connection)
        if parent_permissions and parent_permissions["scope"] == parent_share_scope_spreadsheet_group:
            options = season_options(
                connection,
                allowed_season_id=int(parent_permissions["allowed_season_id"]),
            )
            response = jsonify(
                {
                    "seasons": options,
                    "genders": [
                        {
                            "value": parent_permissions["allowed_gender"],
                            "label": "Male" if parent_permissions["allowed_gender"] == "M" else "Female",
                        }
                    ],
                    "age_groups": [parent_permissions["allowed_age_group"]],
                    "default_season": default_season_key(options),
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
                    "seasons": options,
                    "genders": genders,
                    "age_groups": groups,
                    "default_season": default_season_key(options),
                }
            )
        else:
            response = jsonify(
                {
                    "seasons": options,
                    "genders": [{"value": "M", "label": "Male"}, {"value": "F", "label": "Female"}],
                    "age_groups": available_age_groups_for_results(connection, age_groups=age_groups),
                    "default_season": default_season_key(options),
                }
            )
        response.cache_control.private = True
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
        season_key = request.args.get("season", "")
        if season_key:
            selected_season_id, separator, selected_course = season_key.partition(":")
            if separator:
                season_id = selected_season_id
                course = selected_course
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
            payload = build_spreadsheet_payload(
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
        payload = scoped_meet_payload(
            planned_meet_id,
            gender=request.args.get("gender", ""),
            age_groups=tuple(dict.fromkeys(request.args.getlist("age_group"))),
        )
        if payload is None:
            return jsonify({"error": "That planned meet could not be found."}), 404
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
            count = save_meet_events(get_results_db(), planned_meet_id, event_keys)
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
            payload = build_spreadsheet_payload(
                get_results_db(),
                season_id=season_id,
                gender=gender,
                age_groups=selected_age_groups,
                course=course,
            )
        except ValueError as exc:
            return Response(str(exc), status=400)
        effective_filters = payload["filters"]
        if format_name == "csv" and not request.form.getlist("export_group"):
            age_label = "_".join(effective_filters.get("age_groups") or ())
            label = "-".join(filter(None, (
                str(effective_filters.get("season_label") or ""),
                str(effective_filters.get("gender") or ""),
                age_label,
                str(effective_filters.get("course_code") or ""),
            ))) or "spreadsheet"
            return download_response(render_current_view_csv(payload), filename=f"{label}.csv", mimetype="text/csv")
        if format_name in {"xlsx", "csv"}:
            export_sheets = build_export_sheets(
                get_results_db(),
                season_id=int(effective_filters["season_id"]),
                course_code=str(effective_filters["course_code"]),
            )
            requested_groups = {
                (gender_value, age_group_value)
                for raw in request.form.getlist("export_group")
                for gender_value, separator, age_group_value in (raw.partition("|"),)
                if separator and gender_value in {"M", "F"} and age_group_value in age_groups_available
            }
            allowed_gender = str(scope.get("allowed_gender") or "") if scope else ""
            allowed_age_group = str(scope.get("allowed_age_group") or "") if scope else ""
            export_sheets = [
                sheet
                for sheet in export_sheets
                if (not allowed_gender or sheet["gender"] == allowed_gender)
                and (not allowed_age_group or age_matches_group(sheet["swimmer_age"], allowed_age_group))
                and (
                    not requested_groups
                    or any(
                        sheet["gender"] == selected_gender
                        and age_matches_group(sheet["swimmer_age"], selected_age_group)
                        for selected_gender, selected_age_group in requested_groups
                    )
                )
            ]
            if not export_sheets:
                return Response("No results are available for the selected groups in this season.", status=400)
            workbook_label = "-".join(filter(None, (
                str(effective_filters.get("season_label") or ""),
                str(effective_filters.get("course_code") or ""),
            ))) or "spreadsheet"
            if format_name == "xlsx":
                return download_response(
                    render_xlsx_export(export_sheets),
                    filename=f"{workbook_label}.xlsx",
                    mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            return download_response(
                render_csv_zip_export(export_sheets),
                filename=f"{workbook_label}-csv.zip",
                mimetype="application/zip",
            )
        return Response("Unsupported export format.", status=400)

    @app.post("/spreadsheet/export/meet/<int:planned_meet_id>/<format_name>")
    def spreadsheet_meet_export(planned_meet_id: int, format_name: str) -> Response:
        if not is_valid_csrf_request(enabled=csrf_enabled):
            return Response("Invalid request token.", status=400)
        payload = scoped_meet_payload(
            planned_meet_id,
            gender=request.form.get("gender", ""),
            age_groups=tuple(dict.fromkeys(request.form.getlist("age_group"))),
        )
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
        payload = request_json_object()
        entries = payload.get("entries") if payload else None
        if not isinstance(entries, list) or any(not isinstance(entry, dict) for entry in entries):
            return jsonify({"error": "entries must be a list."}), 400
        requested_gender = str(payload.get("gender") or "") if payload else ""
        requested_age_groups = (payload.get("age_groups") or []) if payload else []
        if not isinstance(requested_age_groups, list) or any(not isinstance(group, str) for group in requested_age_groups):
            return jsonify({"error": "age_groups must be a list."}), 400
        scoped_payload = scoped_meet_payload(
            planned_meet_id,
            gender=requested_gender,
            age_groups=tuple(requested_age_groups),
        )
        if scoped_payload is None:
            return jsonify({"error": "That planned meet could not be found."}), 404
        if not scoped_payload.get("can_edit"):
            return jsonify({"error": scoped_payload.get("edit_error") or "Meet entries cannot be edited."}), 403
        visible_swimmer_ids = {int(swimmer["swimmer_id"]) for swimmer in scoped_payload["swimmers"]}
        try:
            count = save_meet_entries(
                get_results_db(),
                planned_meet_id,
                entries,
                updated_at=datetime.now(UTC).isoformat(),
                actor=actor_email(),
                visible_swimmer_ids=visible_swimmer_ids,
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
