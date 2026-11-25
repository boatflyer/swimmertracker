from swimresults.access.context import effective_auth_role
from swimresults.api.downloads import download_response


from flask import Flask, Response, g, render_template, request, url_for


from swimresults.results.exports.service import (
    build_export_sheets,
    normalize_export_selection,
    render_csv_zip_export,
    render_current_view_csv,
    render_xlsx_export,
)

from swimresults.platform.request_db import get_results_db

from swimresults.shared.season import roster_season_label


from swimresults.shared.web_security import is_valid_csrf_request

from swimresults.meets.service import list_meet_choices

from swimresults.results.groups.service import build_spreadsheet_payload


def register_spreadsheet_routes(app: Flask, *, csrf_enabled: bool = True) -> None:
    def meet_entry_edit_allowed() -> bool:
        if effective_auth_role() not in {"coach", "admin", "owner"}:
            return False
        scope = getattr(g, "coach_scope", None)
        return not scope or bool(scope.get("can_manage_meets"))

    @app.get("/team-results/group-sheet")
    @app.get("/spreadsheet")
    def spreadsheet() -> str:
        connection = get_results_db()
        planned_meets = (
            list_meet_choices(connection) if meet_entry_edit_allowed() else []
        )
        planned_meet_id = request.args.get("planned_meet_id", type=int)
        selected_planned_meet = next(
            (
                meet
                for meet in planned_meets
                if int(meet["planned_meet_id"]) == planned_meet_id
            ),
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
            can_edit_previous_bests=effective_auth_role() in {"coach", "admin"},
        )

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
        if format_name not in {"xlsx", "csv"}:
            return Response("Unsupported export format.", status=400)
        if format_name == "csv" and "export_group" not in request.form:
            try:
                payload = build_spreadsheet_payload(
                    get_results_db(), season_id=season_id, gender=gender,
                    age_groups=selected_age_groups, course=course,
                )
            except ValueError as exc:
                return Response(str(exc), status=400)
            effective_filters = payload["filters"]
            age_label = "_".join(effective_filters.get("age_groups") or ())
            label = (
                "-".join(
                    filter(
                        None,
                        (
                            str(effective_filters.get("season_label") or ""),
                            str(effective_filters.get("gender") or ""),
                            age_label,
                            str(effective_filters.get("course_code") or ""),
                        ),
                    )
                )
                or "spreadsheet"
            )
            return download_response(
                render_current_view_csv(payload),
                filename=f"{label}.csv",
                mimetype="text/csv",
                audit_action="spreadsheet.results_exported",
                audit_description="Group Times export generated.",
                audit_metadata={
                    "format": "csv", "season_id": effective_filters["season_id"],
                    "course": effective_filters["course_code"], "gender": effective_filters["gender"],
                    "age_groups": effective_filters["age_groups"],
                },
            )
        try:
            selection = normalize_export_selection(
                get_results_db(), season_id=season_id, course=course, gender=gender,
                age_groups=selected_age_groups, coach_scope=scope, format_name=format_name,
                requested_groups=tuple(request.form.getlist("export_group"))
                if "export_group" in request.form else None,
            )
            export_sheets = build_export_sheets(get_results_db(), selection=selection)
        except ValueError as exc:
            return Response(str(exc), status=400)
        effective_filters = {
            "season_label": roster_season_label(selection.group.season_id, selection.group.course_code),
            "course_code": selection.group.course_code,
        }
        workbook_label = (
            "-".join(
                filter(
                    None,
                    (
                        str(effective_filters.get("season_label") or ""),
                        str(effective_filters.get("course_code") or ""),
                    ),
                )
            )
            or "spreadsheet"
        )
        workbook = format_name == "xlsx"
        return download_response(
            (render_xlsx_export if workbook else render_csv_zip_export)(export_sheets),
            filename=f"{workbook_label}.xlsx" if workbook else f"{workbook_label}-csv.zip",
            mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" if workbook else "application/zip",
            audit_action="spreadsheet.results_exported",
            audit_description="Group Times export generated.",
            audit_metadata={
                "format": "xlsx" if workbook else "csv-zip", "season_id": selection.group.season_id,
                "course": selection.group.course_code, "sheet_count": len(export_sheets),
                "sheets": [sheet["title"] for sheet in export_sheets],
            },
        )
