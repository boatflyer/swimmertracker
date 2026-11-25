from flask import Response, flash, redirect, render_template, request, session, url_for

from swimresults.access.context import current_tenant, is_valid_csrf
from swimresults.access.email import send_email_change_email
from swimresults.access.profile import repository, service
from swimresults.access.service import hash_share_token
from swimresults.admin.audit.service import record_audit_event
from swimresults.platform.request_db import get_results_db
from swimresults.shared.account_settings import EmailChange


def register_profile_routes(app, *, limiter=None):
    def limit(value, methods=("POST",)):
        return limiter.limit(value, methods=list(methods)) if limiter else lambda function: function

    def account():
        account_id = session.get("coach_account_id")
        if not isinstance(account_id, int):
            raise PermissionError("Account unavailable.")
        return service.own_account(get_results_db(), account_id, current_tenant().slug, int(session.get("auth_revision", 0)))

    def refresh_own_session(updated):
        session["auth_revision"] = updated["auth_revision"]
        if session.get("auth_role") == "admin":
            session["admin_email"] = updated["email"]
            session["admin_auth_source"] = "database"
        else:
            session["coach_email"] = updated["email"]

    @app.get("/account")
    def account_settings():
        try:
            own = account()
        except PermissionError:
            return Response("Account unavailable.", status=403)
        pending = EmailChange.from_row(repository.email_change(get_results_db(), account_id=own["coach_account_id"], club_slug=own["club_slug"]))
        return render_template("account_settings.html", account=own, pending_email=pending)

    def save(section, operation):
        if not is_valid_csrf():
            return Response("Invalid request token.", status=400)
        try:
            own = account()
            operation(own)
        except PermissionError:
            return Response("Account unavailable.", status=403)
        except ValueError as error:
            flash(str(error), "error")
        return redirect(url_for("account_settings", section=section))

    @app.post("/account/profile")
    def account_profile_save():
        def operation(own):
            service.update_name(get_results_db(), account_id=own["coach_account_id"], club_slug=own["club_slug"], expected_revision=own["auth_revision"], name=request.form.get("display_name", ""))
            record_audit_event("account.profile_updated", "Account profile updated.", category="authentication")
            flash("Profile saved.", "success")
        return save("profile", operation)

    @app.post("/account/password")
    @limit("5/hour")
    def account_password_save():
        def operation(own):
            updated = service.update_password(get_results_db(), account_id=own["coach_account_id"], club_slug=own["club_slug"], expected_revision=own["auth_revision"],
                                              current_password=request.form.get("current_password", ""), password=request.form.get("password", ""),
                                              confirmation=request.form.get("confirm_password", ""))
            refresh_own_session(updated)
            record_audit_event("auth.password_changed", "Account password changed.", category="authentication", actor_id=own["coach_account_id"], actor_email=own["email"])
            flash("Password changed. Other sessions have been signed out.", "success")
        return save("security", operation)

    @app.post("/account/email")
    @limit("5/hour")
    def account_email_request():
        def operation(own):
            token, email = service.request_email_change(get_results_db(), account_id=own["coach_account_id"], club_slug=own["club_slug"], expected_revision=own["auth_revision"],
                                                        current_password=request.form.get("current_password", ""), email=request.form.get("email", ""),
                                                        bootstrap_email=session.get("admin_email") if session.get("admin_auth_source") == "file" else None)
            sent = send_email_change_email(to=email, club_name=current_tenant().display_name,
                                          confirm_url=url_for("account_email_confirm", token=token, _external=True))
            if not sent:
                repository.remove_email_change(get_results_db(), hash_share_token(token))
                get_results_db().commit()
                raise ValueError("The confirmation email could not be sent. Your email is unchanged. Try again later.")
            record_audit_event("auth.email_change_requested", "Account email confirmation requested.", category="authentication", actor_id=own["coach_account_id"], actor_email=own["email"])
            flash("Check your new email address to confirm the change.", "success")
        return save("email", operation)

    @app.post("/account/email/cancel")
    def account_email_cancel():
        def operation(own):
            removed = repository.cancel_email_changes(get_results_db(), own["coach_account_id"])
            get_results_db().commit()
            if removed:
                record_audit_event("auth.email_change_cancelled", "Account email change cancelled.", category="authentication")
            flash("Email change cancelled.", "success")
        return save("email", operation)

    @app.route("/confirm-email-change/<token>", methods=["GET", "POST"])
    @limit("20/hour", methods=("GET", "POST"))
    def account_email_confirm(token):
        change = service.valid_email_change(get_results_db(), token=token, club_slug=current_tenant().slug)
        if not change:
            return render_template("email_change_confirm.html", error=service.INVALID_EMAIL_CHANGE), 403
        if request.method == "POST":
            if not is_valid_csrf():
                return Response("Invalid request token.", status=400)
            try:
                updated = service.confirm_email_change(get_results_db(), token=token, club_slug=current_tenant().slug)
            except ValueError as error:
                return render_template("email_change_confirm.html", error=str(error)), 403
            record_audit_event("auth.email_changed", "Account email changed.", category="authentication", actor_id=updated["coach_account_id"], actor_email=updated["email"])
            session.clear()
            flash("Email changed. Sign in with your new address.", "success")
            return redirect(url_for("login", email_changed="1"))
        return render_template("email_change_confirm.html", change=change)
