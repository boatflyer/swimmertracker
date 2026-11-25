from flask import Response, current_app, flash, redirect, request, url_for

from swimresults.access.context import is_valid_csrf
from swimresults.admin.audit.service import record_audit_event
from swimresults.clubs.service import refresh_tenant_configuration, update_club_access_settings
from swimresults.platform.request_db import get_results_db


def register_club_settings_routes(app):
    @app.post("/manage/club-details")
    def club_settings_save():
        if not is_valid_csrf():
            return Response("Invalid request token.", status=400)
        try:
            connection = get_results_db()
            update_club_access_settings(connection, request.form)
            record_audit_event("club.access_settings_updated", "Club access settings updated.", category="administration")
            refresh_tenant_configuration(current_app, connection)
        except ValueError as error:
            flash(str(error), "error")
        else:
            flash("Club details saved.", "success")
        return redirect(url_for("club_manage", section="club-details"))
