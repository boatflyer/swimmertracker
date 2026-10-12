from swimresults.access.context import effective_auth_role
from swimresults.api.downloads import download_response


from flask import Flask, Response, g, render_template, request, url_for


from swimresults.results.exports.service import (
    build_export_sheets,
    render_csv_zip_export,
    render_current_view_csv,
    render_xlsx_export,
)

from swimresults.platform.request_db import get_results_db

from swimresults.shared.constants import AGE_GROUPS, NATIONAL_AGE_GROUPS

from swimresults.shared.time_utils import age_matches_group

from swimresults.shared.web_security import is_valid_csrf_request

from swimresults.meets.service import list_meet_choices

from swimresults.results.groups.service import build_spreadsheet_payload


def register_spreadsheet_routes(app: Flask, *, csrf_enabled: bool = True) -> None:
    age_groups = AGE_GROUPS

    age_groups_available = {*age_groups, *NATIONAL_AGE_GROUPS}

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
            )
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
                if separator
                and gender_value in {"M", "F"}
                and age_group_value in age_groups_available
            }
            allowed_gender = str(scope.get("allowed_gender") or "") if scope else ""
            allowed_age_group = (
                str(scope.get("allowed_age_group") or "") if scope else ""
            )
            export_sheets = [
                sheet
                for sheet in export_sheets
                if (not allowed_gender or sheet["gender"] == allowed_gender)
                and (
                    not allowed_age_group
                    or age_matches_group(sheet["swimmer_age"], allowed_age_group)
                )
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
                return Response(
                    "No results are available for the selected groups in this season.",
                    status=400,
                )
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
