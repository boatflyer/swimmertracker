from datetime import date
from flask import abort, render_template, request, session
from swimresults.admin.audit.service import record_audit_event
from swimresults.platform.request_db import get_results_db
from swimresults.shared.web_security import is_valid_csrf_request
from .repository import transfer_choices, transfer_preview
from .service import transfer_athlete, validate_transfer


def register_athlete_routes(app):
    @app.route("/admin/athletes/transfers", methods=["GET", "POST"])
    def athlete_transfers():
        if session.get("admin_account_role") != "owner":
            abort(403)
        preview = result = None
        error = ""
        if request.method == "POST":
            if not is_valid_csrf_request(enabled=app.config.get("CSRF_ENABLED", True)):
                abort(400)
            try:
                values = validate_transfer(request.form)
                if request.form.get("action") == "confirm":
                    result = transfer_athlete(
                        get_results_db(), request.form, actor=session["admin_email"]
                    )
                    record_audit_event(
                        "athlete.transferred", "Athlete membership transferred.",
                        category="administration",
                        club_slug=result["destination_club"], metadata=result,
                    )
                else:
                    preview = transfer_preview(
                        get_results_db(),
                        **{
                            k: values[k]
                            for k in (
                                "source_club_id",
                                "destination_club_id",
                                "swimmer_id",
                                "roster_id",
                            )
                        },
                    )
            except (ValueError, LookupError) as exc:
                error = str(exc)
        return render_template(
            "athlete_transfers.html",
            **transfer_choices(get_results_db()),
            preview=preview,
            result=result,
            error=error,
            values=request.form,
            today=date.today().isoformat(),
        ), 400 if error else 200
