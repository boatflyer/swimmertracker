from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any, Callable

from flask import Flask, Response, g, redirect, render_template, request, session, url_for

from auditlog.service import record_audit_event
from infra.request_db import get_results_db
from shared.web_security import is_valid_csrf_request
from shared.time_utils import age_matches_group, age_on_date, coach_age_band_for_age

from .service import ATTENDANCE_STATUSES, MEET_COURSES, MEET_STATUSES, validate_meet_form


def register_meet_routes(
    app: Flask,
    *,
    list_planned_meets_fn: Callable[..., list[dict[str, Any]]],
    fetch_planned_meet_fn: Callable[..., dict[str, Any] | None],
    create_planned_meet_fn: Callable[..., int],
    update_planned_meet_fn: Callable[..., None],
    delete_planned_meet_fn: Callable[..., None],
    list_meet_attendance_fn: Callable[..., list[dict[str, Any]]],
    replace_attendance_statuses_fn: Callable[..., None],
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

    def scoped_attendance(meet: dict[str, Any], attendance: list[dict[str, Any]]) -> list[dict[str, Any]]:
        meet_date = date.fromisoformat(str(meet["start_date"]))
        scope = getattr(g, "coach_scope", None) or {}
        allowed_gender = str(scope.get("allowed_gender") or "")
        allowed_age_group = str(scope.get("allowed_age_group") or "")
        visible: list[dict[str, Any]] = []
        for swimmer in attendance:
            age = age_on_date(swimmer.get("birth_date"), meet_date)
            if age is None:
                age = swimmer.get("swimmer_age")
            swimmer["swimmer_age"] = age
            swimmer["age_group"] = coach_age_band_for_age(int(age)) if age is not None else "Unknown age"
            swimmer["groups"] = sorted(filter(None, str(swimmer.get("group_names") or "").split(",")))
            if allowed_gender and swimmer.get("gender") != allowed_gender:
                continue
            if allowed_age_group and not age_matches_group(age, allowed_age_group):
                continue
            visible.append(swimmer)
        return visible

    @app.get("/meets")
    def planned_meets() -> str:
        return render_template(
            "planned_meets.html",
            meets=list_planned_meets_fn(get_results_db()),
            today=date.today().isoformat(),
        )

    @app.post("/meets")
    def planned_meet_create() -> Response | tuple[str, int]:
        if (response := invalid_csrf()) is not None:
            return response
        timestamp = now()
        try:
            values = validate_meet_form(request.form, timestamp=timestamp, actor=actor_email())
            meet_id = create_planned_meet_fn(get_results_db(), values)
        except ValueError as exc:
            return render_template(
                "planned_meets.html",
                meets=list_planned_meets_fn(get_results_db()),
                today=date.today().isoformat(),
                error=str(exc),
            ), 400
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
        meet = fetch_planned_meet_fn(connection, planned_meet_id)
        if meet is None:
            return Response("That planned meet could not be found.", status=404)
        attendance = scoped_attendance(meet, list_meet_attendance_fn(connection, planned_meet_id))
        return render_template(
            "planned_meet_detail.html",
            meet=meet,
            attendance=attendance,
            meet_statuses=MEET_STATUSES,
            meet_courses=MEET_COURSES,
            attendance_statuses=ATTENDANCE_STATUSES,
            today=date.today().isoformat(),
            message=request.args.get("message", ""),
        )

    @app.post("/meets/<int:planned_meet_id>")
    def planned_meet_update(planned_meet_id: int) -> Response:
        if (response := invalid_csrf()) is not None:
            return response
        connection = get_results_db()
        existing = fetch_planned_meet_fn(connection, planned_meet_id)
        if existing is None:
            return Response("That planned meet could not be found.", status=404)
        try:
            values = validate_meet_form(request.form, timestamp=now(), actor=actor_email())
        except ValueError as exc:
            return redirect(url_for("planned_meet_detail", planned_meet_id=planned_meet_id, message=str(exc)))
        update_planned_meet_fn(connection, planned_meet_id, values)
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
        meet = fetch_planned_meet_fn(connection, planned_meet_id)
        if meet is None:
            return Response("That planned meet could not be found.", status=404)
        delete_planned_meet_fn(connection, planned_meet_id)
        record_audit_event(
            "meet.deleted",
            f"Deleted planned meet {meet['name']}.",
            category="meet_planning",
            metadata={"planned_meet_id": planned_meet_id},
        )
        return redirect(url_for("planned_meets"))

    @app.post("/meets/<int:planned_meet_id>/attendance")
    def planned_meet_attendance_update(planned_meet_id: int) -> Response:
        if (response := invalid_csrf()) is not None:
            return response
        connection = get_results_db()
        meet = fetch_planned_meet_fn(connection, planned_meet_id)
        if meet is None:
            return Response("That planned meet could not be found.", status=404)
        all_attendance = list_meet_attendance_fn(connection, planned_meet_id)
        visible_attendance = scoped_attendance(meet, all_attendance)
        visible_ids = {int(swimmer["swimmer_id"]) for swimmer in visible_attendance}
        statuses = {
            int(swimmer["swimmer_id"]): str(swimmer["attendance_status"])
            for swimmer in all_attendance
        }
        for key, value in request.form.items():
            if not key.startswith("attendance_") or not key[11:].isdigit():
                continue
            swimmer_id = int(key[11:])
            if swimmer_id in visible_ids and value in ATTENDANCE_STATUSES:
                statuses[swimmer_id] = value
        replace_attendance_statuses_fn(
            connection, planned_meet_id, statuses, updated_at=now(), actor=actor_email()
        )
        record_audit_event(
            "meet.attendance_updated",
            f"Updated attendance for {len(statuses)} swimmers.",
            category="meet_planning",
            metadata={"planned_meet_id": planned_meet_id, "swimmer_count": len(statuses)},
        )
        return redirect(url_for("planned_meet_detail", planned_meet_id=planned_meet_id, message="Attendance saved."))
