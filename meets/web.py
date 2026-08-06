from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any, Callable

from flask import Flask, Response, redirect, render_template, request, session, url_for

from auditlog.service import record_audit_event
from infra.request_db import get_results_db
from shared.web_security import is_valid_csrf_request
from .service import MEET_COURSES, MEET_STATUSES, validate_meet_form


def register_meet_routes(
    app: Flask,
    *,
    list_planned_meets_fn: Callable[..., list[dict[str, Any]]],
    fetch_planned_meet_fn: Callable[..., dict[str, Any] | None],
    create_planned_meet_fn: Callable[..., int],
    update_planned_meet_fn: Callable[..., None],
    delete_planned_meet_fn: Callable[..., None],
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
        return render_template(
            "planned_meet_detail.html",
            meet=meet,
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
