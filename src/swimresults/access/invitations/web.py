from flask import Response, flash, redirect, render_template, request, session, url_for

from swimresults.admin.audit.service import record_audit_event
from swimresults.access.context import external_club_url, is_valid_csrf, scope_age_groups
from swimresults.access.email import send_invitation_email
from swimresults.access.invitations.service import accept_invitation, cancel_invitation, create_invitation, record_delivery, valid_invitation
from swimresults.access.session_security import apply_coach_account_to_session
from swimresults.clubs.branding.service import branding_profile
from swimresults.platform.request_db import get_results_db


def register_invitation_routes(app, *, limiter=None):
    @app.post("/manage/invitations")
    def invitation_create():
        if not is_valid_csrf():
            return Response("Invalid request token.", status=400)
        connection = get_results_db()
        try:
            row, token = create_invitation(connection, email=request.form.get("email", ""),
                                           created_by=str(session.get("coach_email") or session.get("admin_email") or ""))
        except ValueError as error:
            flash(str(error), "error")
        else:
            sent = send_invitation_email(to=row["email"], club_name=branding_profile(connection).display_name,
                                         invite_url=external_club_url("invitation_accept", token=token))
            record_delivery(connection, row["invitation_id"], succeeded=sent)
            record_audit_event("invitation.sent" if sent else "invitation.failed", "Coach invitation sent." if sent else "Coach invitation could not be sent.", category="authentication", metadata={"invitation_id": row["invitation_id"], "email": row["email"]})
            flash("Invitation sent." if sent else "The invitation could not be sent. Check email configuration and try again.", "success" if sent else "error")
        return redirect(url_for("club_manage", section="coaches"))

    @app.post("/manage/invitations/<invitation_id>/cancel")
    def invitation_cancel(invitation_id):
        if not is_valid_csrf():
            return Response("Invalid request token.", status=400)
        try:
            cancel_invitation(get_results_db(), invitation_id)
        except LookupError as error:
            return Response(str(error), status=404)
        except ValueError as error:
            flash(str(error), "error")
        else:
            record_audit_event("invitation.cancelled", "Coach invitation cancelled.", category="authentication", metadata={"invitation_id": invitation_id})
            flash("Invitation cancelled.", "success")
        return redirect(url_for("club_manage", section="coaches"))

    def accept(token):
        connection = get_results_db()
        try:
            invitation = valid_invitation(connection, token)
        except ValueError as error:
            return render_template("invitation_signup.html", invitation=None, error=str(error)), 403
        error = ""
        status = 200
        if request.method == "POST":
            if not is_valid_csrf():
                error, status = "Invalid request token.", 400
            else:
                try:
                    account = accept_invitation(connection, token, password=request.form.get("password", ""),
                                                confirm_password=request.form.get("confirm_password", ""), email=request.form.get("email"))
                except ValueError as exception:
                    error, status = str(exception), 400
                else:
                    session.clear()
                    session.permanent = True
                    session["auth_role"] = "coach"
                    apply_coach_account_to_session(session, account, age_groups=scope_age_groups)
                    record_audit_event("invitation.accepted", "Invited coach account created with full access.", category="authentication")
                    return redirect(url_for("index"))
        return render_template("invitation_signup.html", invitation=invitation, error=error), status

    if limiter is not None:
        accept = limiter.limit("5/hour", methods=["POST"])(accept)
    app.route("/invite/<token>", methods=["GET", "POST"], endpoint="invitation_accept")(accept)
