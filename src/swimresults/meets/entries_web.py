from swimresults.api.downloads import download_response
from swimresults.api.access import AccessContext

from swimresults.meets.application import scoped_meet_payload

from datetime import UTC, datetime


from flask import Flask, Response, request, session


from swimresults.admin.audit.service import record_audit_event

from swimresults.meets.exports import render_meet_entries_csv, render_meet_entries_xlsx

from swimresults.platform.request_db import get_results_db



from swimresults.shared.web_security import is_valid_csrf_request


def register_meet_entry_routes(app: Flask, *, csrf_enabled: bool = True) -> None:

    def actor_email() -> str:
        return str(
            session.get("coach_email") or session.get("admin_email") or "unknown"
        )

    def entry_command(meet_id, operation):
        from swimresults.api.http import json_command, idempotency_key, success
        from swimresults.api.commands import execute_once
        from swimresults.meets.application import save_program, save_entries

        payload = json_command(csrf_enabled=csrf_enabled)
        key = idempotency_key()
        access = AccessContext.from_request()

        def execute():
            if operation == "events":
                return save_program(get_results_db(), access, meet_id, payload)
            return save_entries(
                get_results_db(),
                access,
                meet_id,
                payload,
                actor=actor_email(),
                timestamp=datetime.now(UTC).isoformat(),
            )

        data = execute_once(
            get_results_db(),
            club_id=access.club_id,
            principal=f"{access.role}:{access.principal_id}",
            command=f"meets.{operation}:{meet_id}",
            key=key,
            payload=payload,
            execute=execute,
        )
        record_audit_event(
            f"meet.{operation}_updated",
            "Meet entry program saved.",
            category="meet_planning",
            metadata={"planned_meet_id": meet_id, **data},
        )
        return success(data)

    @app.post("/api/v1/meets/<int:planned_meet_id>/events")
    def spreadsheet_meet_events_update(planned_meet_id):
        return entry_command(planned_meet_id, "events")

    @app.post("/spreadsheet/export/meet/<int:planned_meet_id>/<format_name>")
    def spreadsheet_meet_export(planned_meet_id: int, format_name: str) -> Response:
        if not is_valid_csrf_request(enabled=csrf_enabled):
            return Response("Invalid request token.", status=400)
        payload = scoped_meet_payload(
            get_results_db(),
            AccessContext.from_request(),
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

    @app.post("/api/v1/meets/<int:planned_meet_id>/entries")
    def spreadsheet_meet_entries_update(planned_meet_id):
        return entry_command(planned_meet_id, "entries")
