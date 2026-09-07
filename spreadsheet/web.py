from queries.access import AccessContext
from .application import scoped_meet_payload

from datetime import UTC, datetime
from typing import Any

from flask import Flask, Response, g, render_template, request, session, url_for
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
from shared.time_utils import age_matches_group
from shared.web_security import is_valid_csrf_request
from meets.repository import list_planned_meets
from .service import build_spreadsheet_payload


def available_age_groups_for_results(
    connection: Any,
    *,
    age_groups: tuple[str, ...],
    gender: str = "",
) -> list[str]:
    return list(age_groups)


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


    age_groups_available = {*age_groups, *NATIONAL_AGE_GROUPS}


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


    def entry_command(meet_id, operation):
        from api.http import json_command, idempotency_key, success
        from api.commands import execute_once
        from .application import save_program, save_entries
        payload=json_command(csrf_enabled=csrf_enabled)
        key=idempotency_key()
        access=AccessContext.from_request()
        def execute():
            if operation=='events':
                return save_program(get_results_db(),access,meet_id,payload)
            return save_entries(get_results_db(),access,meet_id,payload,actor=actor_email(),timestamp=datetime.now(UTC).isoformat())
        data=execute_once(get_results_db(),club_id=access.club_id,principal=f'{access.role}:{access.principal_id}',
                          command=f'meets.{operation}:{meet_id}',key=key,payload=payload,execute=execute)
        record_audit_event(f'meet.{operation}_updated','Meet entry program saved.',category='meet_planning',metadata={'planned_meet_id':meet_id,**data})
        return success(data)

    @app.post("/api/v1/meets/<int:planned_meet_id>/events")
    def spreadsheet_meet_events_update(planned_meet_id):
        return entry_command(planned_meet_id,'events')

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
            get_results_db(), AccessContext.from_request(), planned_meet_id,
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

    @app.post("/api/v1/meets/<int:planned_meet_id>/entries")
    def spreadsheet_meet_entries_update(planned_meet_id):
        return entry_command(planned_meet_id,'entries')
