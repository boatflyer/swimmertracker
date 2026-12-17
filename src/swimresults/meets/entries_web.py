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

    def entry_command(meet_id=None):
        from swimresults.api.http import json_command, idempotency_key, success
        from swimresults.api.commands import execute_once
        from swimresults.meets.application import save_entries, save_entry_changes

        payload = json_command(csrf_enabled=csrf_enabled)
        key = idempotency_key()
        access = AccessContext.from_request()

        def execute():
            if meet_id is None:
                return save_entry_changes(
                    get_results_db(), access, payload, actor=actor_email(), timestamp=datetime.now(UTC).isoformat()
                )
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
            command=f"meets.entries:{meet_id}" if meet_id is not None else "meets.entries",
            key=key,
            payload=payload,
            execute=execute,
            after_commit=lambda result: record_audit_event(
                "meet.entries_updated", "Meet entries saved.", category="meet_planning",
                metadata={"planned_meet_id": meet_id, **result} if meet_id is not None else result,
            ),
        )
        return success(data)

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
        formats = {
            "xlsx": (render_meet_entries_xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
            "csv": (render_meet_entries_csv, "text/csv"),
        }
        if format_name not in formats:
            return Response("Unsupported export format.", status=400)
        render, mimetype = formats[format_name]
        return download_response(
            render(payload), filename=f"{filename}-entries.{format_name}", mimetype=mimetype,
            audit_action="spreadsheet.meet_entries_exported",
            audit_description="Meet entries export generated.",
            audit_metadata={"format": format_name, "planned_meet_id": planned_meet_id},
        )

    @app.post("/api/v1/meets/entries")
    def spreadsheet_entry_changes():
        return entry_command()

    @app.post("/api/v1/meets/<int:planned_meet_id>/entries")
    def spreadsheet_meet_entries_update(planned_meet_id):
        return entry_command(planned_meet_id)
