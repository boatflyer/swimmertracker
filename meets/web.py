from __future__ import annotations

from datetime import UTC, date, datetime
from flask import Flask, Response, redirect, render_template, request, session, url_for

from auditlog.service import record_audit_event
from imports.repository import list_import_runs_for_planned_meet
from infra.request_db import get_results_db
from shared.season import (
    course_type_for_date,
    dashboard_season_id_for_date,
    meet_course_type_for_date,
    roster_season_label,
    season_course_sort_key,
)
from shared.web_security import is_valid_csrf_request
from .repository import (
    create_planned_meet,
    fetch_planned_meet,
    list_planned_meets,
    update_planned_meet,
)
from .repository import meet_deletion_summary, orphan_result_preview
from .service import delete_planned_meet
from .service import MEET_COURSES, MEET_STATUSES, validate_meet_form


def _meet_date_label(start_value: str, end_value: str | None) -> str:
    start = date.fromisoformat(start_value)
    end = date.fromisoformat(end_value) if end_value else start
    start_month = start.strftime("%b")
    end_month = end.strftime("%b")
    if start == end:
        return f"{start_month} {start.day}, {start.year}"
    if start.year == end.year and start.month == end.month:
        return f"{start_month} {start.day}–{end.day}, {start.year}"
    if start.year == end.year:
        return f"{start_month} {start.day} – {end_month} {end.day}, {start.year}"
    return f"{start_month} {start.day}, {start.year} – {end_month} {end.day}, {end.year}"


def register_meet_routes(
    app: Flask,
    *,
    csrf_enabled: bool = True,
) -> None:
    def actor_email() -> str:
        return str(session.get("coach_email") or session.get("admin_email") or "unknown")

    def now() -> str:
        return datetime.now(UTC).isoformat()

    def invalid_csrf() -> Response | None:
        if is_valid_csrf_request(enabled=csrf_enabled):
            return None
        return Response("This form expired. Refresh the page and try again.", status=400)

    def meet_list_context(*, error: str = "") -> dict[str, object]:
        today_value = date.today()
        meets = list_planned_meets(get_results_db())
        for meet in meets:
            meet["date_label"] = _meet_date_label(str(meet["start_date"]), meet.get("end_date"))
            meet["course_type"] = meet_course_type_for_date(date.fromisoformat(str(meet["start_date"])))
        default_season_id = dashboard_season_id_for_date(today_value)
        default_course_type = course_type_for_date(today_value)
        default_season_key = f"{default_season_id}:{default_course_type}"
        season_ids = {default_season_id}
        season_ids.update(int(meet["season_id"]) for meet in meets if meet.get("season_id") is not None)
        season_keys = {
            (season_id, season_course_type)
            for season_id in season_ids
            for season_course_type in ("short", "long")
        }
        return {
            "meets": meets,
            "today": today_value.isoformat(),
            "default_season_key": default_season_key,
            "season_options": [
                {
                    "value": f"{season_id}:{season_course_type}",
                    "label": roster_season_label(season_id, season_course_type),
                }
                for season_id, season_course_type in sorted(
                    season_keys,
                    key=lambda item: season_course_sort_key(item[0], item[1]),
                )
            ],
            "error": error,
        }

    @app.get("/meets/orphan-results")
    def orphan_results_preview() -> str:
        from pathlib import Path
        rows = orphan_result_preview(get_results_db())
        for row in rows:
            row["source_file"] = Path(row.pop("source_url")).name
        return render_template("orphan_results.html", rows=rows)

    @app.get("/meets")
    def planned_meets() -> str:
        return render_template("planned_meets.html", **meet_list_context())

    @app.post("/meets")
    def planned_meet_create() -> Response | tuple[str, int]:
        if (response := invalid_csrf()) is not None:
            return response
        timestamp = now()
        try:
            values = validate_meet_form(request.form, timestamp=timestamp, actor=actor_email())
            meet_id = create_planned_meet(get_results_db(), values)
        except ValueError as exc:
            return render_template("planned_meets.html", **meet_list_context(error=str(exc))), 400
        record_audit_event(
            "meet.created",
            f"Created planned meet {values['name']}.",
            category="meet_planning",
            metadata={"planned_meet_id": meet_id, "start_date": values["start_date"]},
        )
        return redirect(url_for("planned_meet_detail", planned_meet_id=meet_id))

    @app.get("/meets/<int:planned_meet_id>")
    def planned_meet_detail(planned_meet_id: int) -> str | Response:
        connection = get_results_db()
        meet = fetch_planned_meet(connection, planned_meet_id)
        if meet is None:
            return Response("That planned meet could not be found.", status=404)
        return render_template(
            "planned_meet_detail.html",
            deletion_summary=meet_deletion_summary(connection, planned_meet_id),
            meet=meet,
            result_files=list_import_runs_for_planned_meet(connection, planned_meet_id),
            meet_statuses=MEET_STATUSES,
            meet_courses=MEET_COURSES,
            today=date.today().isoformat(),
            message=request.args.get("message", ""),
        )

    @app.post("/meets/<int:planned_meet_id>")
    def planned_meet_update(planned_meet_id: int) -> Response:
        if (response := invalid_csrf()) is not None:
            return response
        connection = get_results_db()
        existing = fetch_planned_meet(connection, planned_meet_id)
        if existing is None:
            return Response("That planned meet could not be found.", status=404)
        try:
            values = validate_meet_form(request.form, timestamp=now(), actor=actor_email())
        except ValueError as exc:
            return redirect(
                url_for(
                    "planned_meet_detail",
                    planned_meet_id=planned_meet_id,
                    edit="1",
                    message=str(exc),
                )
            )
        update_planned_meet(connection, planned_meet_id, values)
        record_audit_event(
            "meet.updated",
            f"Updated planned meet {values['name']}.",
            category="meet_planning",
            metadata={"planned_meet_id": planned_meet_id},
        )
        return redirect(url_for("planned_meet_detail", planned_meet_id=planned_meet_id, message="Meet details saved."))

    @app.post("/meets/<int:planned_meet_id>/delete")
    def planned_meet_delete(planned_meet_id: int) -> Response:
        if (response := invalid_csrf()) is not None:
            return response
        connection = get_results_db()
        meet = fetch_planned_meet(connection, planned_meet_id)
        if meet is None:
            return Response("That planned meet could not be found.", status=404)
        summary = delete_planned_meet(connection, planned_meet_id)
        record_audit_event(
            "meet.deleted",
            f"Deleted planned meet {meet['name']}.",
            category="meet_planning",
            metadata={"planned_meet_id": planned_meet_id, **summary},
        )
        return redirect(url_for("planned_meets"))
