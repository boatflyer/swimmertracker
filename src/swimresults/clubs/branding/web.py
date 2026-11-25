from hashlib import sha256
from io import BytesIO

from flask import Response, current_app, flash, redirect, request, send_file, url_for

from swimresults.access.context import is_valid_csrf
from swimresults.admin.audit.service import record_audit_event
from swimresults.clubs.branding.repository import fetch_branding
from swimresults.clubs.branding.service import update_branding
from swimresults.clubs.service import refresh_tenant_configuration
from swimresults.platform.request_db import get_results_db


def register_branding_routes(app):
    @app.get("/branding/logo")
    def branding_logo():
        row = fetch_branding(get_results_db()) or {}
        logo = row.get("logo_data")
        if not logo:
            return Response("Logo not found.", status=404)
        return send_file(BytesIO(logo), mimetype="image/png", etag=sha256(logo).hexdigest(), max_age=0)

    def save(*, reset=False):
        if not is_valid_csrf():
            return Response("Invalid request token.", status=400)
        try:
            connection = get_results_db()
            update_branding(connection, request.form, upload=request.files.get("logo"), reset=reset)
            record_audit_event(
                "club.branding_reset" if reset else "club.branding_updated",
                "Club appearance reset." if reset else "Club appearance updated.",
                category="administration",
            )
            refresh_tenant_configuration(current_app, connection)
        except ValueError as error:
            flash(str(error), "error")
        else:
            flash("Appearance reset." if reset else "Club branding saved.", "success")
        return redirect(url_for("club_manage", section="branding"))

    @app.post("/manage/branding")
    def branding_save():
        return save()

    @app.post("/manage/branding/reset")
    def branding_reset():
        return save(reset=True)
