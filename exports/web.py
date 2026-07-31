from __future__ import annotations

import secrets
from io import BytesIO
from typing import Any, Callable

from flask import Flask, Response, send_file, request, session

from auditlog.service import record_audit_event
from infra.request_db import current_tenant, get_results_db
from shared.constants import SPREADSHEET_COURSE_LABELS

from .service import build_export_sheets, render_csv_zip_export, render_xlsx_export


def register_export_routes(
    app: Flask,
    *,
    available_seasons_fn: Callable[[Any], list[dict[str, Any]]],
    csrf_enabled: bool = True,
) -> None:
    def is_valid_csrf() -> bool:
        if not csrf_enabled:
            return True
        expected = session.get("csrf_token")
        provided = request.form.get("csrf_token", "")
        return bool(
            isinstance(expected, str)
            and expected
            and provided
            and secrets.compare_digest(expected, provided)
        )

    @app.post("/manage/export")
    def club_manage_export() -> Response:
        if not is_valid_csrf():
            return Response("Invalid request token.", status=400)

        raw_season_id = str(request.form.get("season_id") or "").strip()
        course_code = str(request.form.get("course") or "").strip().upper()
        export_format = str(request.form.get("format") or "").strip().lower()
        if not raw_season_id.isdigit():
            return Response("Choose a valid season.", status=400)
        season_id = int(raw_season_id)
        available_ids = {int(row["id"]) for row in available_seasons_fn(get_results_db())}
        if season_id not in available_ids:
            return Response("Choose an available season.", status=400)
        if course_code not in SPREADSHEET_COURSE_LABELS:
            return Response("Choose a valid course.", status=400)
        if export_format not in {"xlsx", "csv"}:
            return Response("Choose XLSX or CSV.", status=400)

        sheets = build_export_sheets(get_results_db(), season_id=season_id, course_code=course_code)
        if not sheets:
            return Response("No exportable results were found for that season and course.", status=400)

        tenant_slug = current_tenant().slug
        season_slug = sheets[0]["season_label"].replace("-", "_")
        course_slug = sheets[0]["course"].lower()
        if export_format == "xlsx":
            payload = render_xlsx_export(sheets)
            response = send_file(
                BytesIO(payload),
                mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                as_attachment=True,
                download_name=f"{tenant_slug}_{season_slug}_{course_slug}_results.xlsx",
            )
        else:
            payload = render_csv_zip_export(sheets)
            response = send_file(
                BytesIO(payload),
                mimetype="application/zip",
                as_attachment=True,
                download_name=f"{tenant_slug}_{season_slug}_{course_slug}_results_csv.zip",
            )
        response.cache_control.private = True
        response.cache_control.no_store = True
        response.cache_control.max_age = 0
        response.headers["Pragma"] = "no-cache"
        record_audit_event(
            "data.exported",
            f"Exported {sheets[0]['season_label']} {sheets[0]['course']} results as {export_format.upper()}.",
            category="data_export",
            metadata={"format": export_format, "season_id": season_id, "course": course_code, "sheet_count": len(sheets)},
        )
        return response
