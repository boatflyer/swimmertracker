from __future__ import annotations
from swimresults.access.context import club_slug_for_email
from swimresults.access.context import external_club_url
from swimresults.access.context import is_admin_session
from swimresults.access.context import is_coach_session
from swimresults.access.context import is_valid_csrf
from swimresults.access.context import tenant_domain_rules_label

import secrets

from datetime import UTC, datetime, timedelta

from typing import Any

from flask import (
    Response,
    current_app,
    redirect,
    render_template,
    request,
    session,
    url_for,
)


from werkzeug.security import generate_password_hash

from swimresults.admin.audit.service import record_audit_event

from swimresults.access.admin_login import (
    admin_login_password_hash,
    verify_admin_credentials,
    verify_password_with_optional_pepper,
)

from swimresults.access.repository import (
    consume_email_verification_token,
    create_coach_account,
    create_email_verification_token,
    create_password_reset_token,
    fetch_coach_account_by_email,
    fetch_password_reset_token,
    mark_coach_email_verified,
    reset_password_with_token,
    upsert_owner_account,
    fetch_coach_account_by_id,
)


from swimresults.access.service import (
    MAX_AUTH_PASSWORD_LENGTH,
    hash_share_token,
    is_expired,
    is_bounded_auth_password,
    is_safe_next_path,
    is_valid_auth_email,
)

from swimresults.platform.request_db import current_tenant, get_results_db

from swimresults.access.email import send_password_reset_email, send_verification_email


def register_account_routes(app, *, limiter=None):
    _limit = (
        limiter.limit
        if limiter is not None
        else lambda value, **options: lambda function: function
    )
    email_verification_rate_limit = str(
        app.config.get("EMAIL_VERIFICATION_RATE_LIMIT", "30/hour")
    )
    login_rate_limit = str(app.config.get("LOGIN_RATE_LIMIT", "10/minute"))
    password_reset_rate_limit = str(
        app.config.get("PASSWORD_RESET_RATE_LIMIT", "5/hour")
    )
    password_reset_token_rate_limit = str(
        app.config.get("PASSWORD_RESET_TOKEN_RATE_LIMIT", "20/hour")
    )
    signup_rate_limit = str(app.config.get("SIGNUP_RATE_LIMIT", "5/hour"))

    @app.get("/login", endpoint="legacy_club_login")
    def legacy_club_login() -> Response:
        tenant_slug = current_tenant().slug
        next_target = request.args.get("next", "")
        if not (
            is_safe_next_path(next_target)
            and next_target.startswith(f"/club/{tenant_slug}/")
        ):
            next_target = f"/club/{tenant_slug}/"
        values = {"next": next_target}
        email = request.args.get("email", "").strip().lower()[:254]
        if email:
            values["email"] = email
        return redirect(url_for("login", **values))

    @app.route("/forgot-password", methods=["GET", "POST"])
    @_limit(password_reset_rate_limit, methods=["POST"])
    def forgot_password() -> str | Response:
        tenant = current_tenant()
        if not request.environ.get("swimresults.club_slug"):
            return redirect(url_for("index"))

        error = ""
        request_received = False
        email = ""
        if request.method == "POST":
            if not is_valid_csrf():
                return render_template(
                    "forgot_password.html",
                    error="Invalid request token.",
                    request_received=False,
                    email=email,
                ), 400
            email = request.form.get("email", "").strip().lower()
            if not is_valid_auth_email(email):
                error = "Enter a valid email address."
            else:
                account = fetch_coach_account_by_email(
                    get_results_db(),
                    email=email,
                    club_slug=tenant.slug,
                )
                if account and (
                    account.get("is_active") or account.get("email_verified_at")
                ):
                    now = datetime.now(UTC)
                    token = secrets.token_urlsafe(32)
                    create_password_reset_token(
                        get_results_db(),
                        coach_account_id=int(account["coach_account_id"]),
                        token_hash=hash_share_token(token),
                        created_at=now.isoformat(),
                        expires_at=(now + timedelta(hours=1)).isoformat(),
                    )
                    sent = send_password_reset_email(
                        to=email,
                        club_name=tenant.display_name,
                        reset_url=external_club_url("reset_password", token=token),
                    )
                    if sent:
                        record_audit_event(
                            "auth.password_reset_requested",
                            "Password reset email sent.",
                            category="authentication",
                            club_slug=tenant.slug,
                            actor_type="anonymous",
                            actor_id=int(account["coach_account_id"]),
                            actor_email=email,
                        )
                request_received = True

        return render_template(
            "forgot_password.html",
            error=error,
            request_received=request_received,
            email=email,
        )

    @app.route("/reset-password/<token>", methods=["GET", "POST"])
    @_limit(password_reset_token_rate_limit, methods=["GET", "POST"])
    def reset_password(token: str) -> str | Response:
        connection = get_results_db()
        club_slug = str(request.environ.get("swimresults.club_slug") or "")
        token_hash = hash_share_token(token)
        candidate = fetch_password_reset_token(
            connection,
            token_hash=token_hash,
            club_slug=club_slug,
        )
        token_valid = bool(candidate and not is_expired(candidate.get("expires_at")))
        error = ""

        if request.method == "POST" and token_valid:
            if not is_valid_csrf():
                return render_template(
                    "reset_password.html",
                    token_valid=True,
                    error="Invalid request token.",
                    token=token,
                ), 400
            password = request.form.get("password", "")
            confirm_password = request.form.get("confirm_password", "")
            if len(password) < 8:
                error = "Password must be at least 8 characters."
            elif (
                len(password) > MAX_AUTH_PASSWORD_LENGTH
                or len(confirm_password) > MAX_AUTH_PASSWORD_LENGTH
            ):
                error = (
                    f"Password must be {MAX_AUTH_PASSWORD_LENGTH} characters or fewer."
                )
            elif password != confirm_password:
                error = "Passwords do not match."
            else:
                record = reset_password_with_token(
                    connection,
                    token_hash=token_hash,
                    club_slug=club_slug,
                    password_hash=generate_password_hash(password),
                    reset_at=datetime.now(UTC).isoformat(),
                )
                if record is not None:
                    record_audit_event(
                        "auth.password_reset_completed",
                        "Coach password reset completed.",
                        category="authentication",
                        club_slug=club_slug,
                        actor_type="anonymous",
                        actor_id=int(record["coach_account_id"]),
                        actor_email=str(record.get("email") or ""),
                    )
                    return redirect(url_for("login", password_reset="1"))
                token_valid = False

        return render_template(
            "reset_password.html",
            token_valid=token_valid,
            error=error,
            token=token,
        ), (200 if token_valid else 403)

    @app.route("/signup", methods=["GET", "POST"])
    @_limit(signup_rate_limit, methods=["POST"])
    def signup() -> str | Response:
        if is_coach_session():
            return redirect(url_for("index"))

        tenant = current_tenant()
        explicit_slug = request.environ.get("swimresults.club_slug")
        if not explicit_slug:
            return redirect(url_for("index"))

        error = ""
        email = ""
        allowed_domains = (
            tenant_domain_rules_label() or "contact your club administrator"
        )
        if request.method == "POST":
            if not is_valid_csrf():
                return render_template(
                    "signup.html",
                    error="Invalid request token.",
                    club_slug=tenant.slug,
                    club_name=tenant.display_name,
                    allowed_domains=allowed_domains,
                    email=request.form.get("email", "").strip().lower(),
                ), 400

            email = request.form.get("email", "").strip().lower()
            password = request.form.get("password", "")
            confirm_password = request.form.get("confirm_password", "")
            mapped_slug = club_slug_for_email(email)

            if not is_valid_auth_email(email):
                error = "Enter a valid club email address."
            elif mapped_slug is None:
                error = f"Use a club email address: {allowed_domains}."
            elif mapped_slug != tenant.slug:
                error = f"Email domain does not match this club. Use /club/{mapped_slug}/signup."
            elif len(password) < 8:
                error = "Password must be at least 8 characters."
            elif (
                len(password) > MAX_AUTH_PASSWORD_LENGTH
                or len(confirm_password) > MAX_AUTH_PASSWORD_LENGTH
            ):
                error = (
                    f"Password must be {MAX_AUTH_PASSWORD_LENGTH} characters or fewer."
                )
            elif password != confirm_password:
                error = "Passwords do not match."
            else:
                existing = fetch_coach_account_by_email(
                    get_results_db(), email=email, club_slug=tenant.slug
                )
                if existing is not None:
                    error = (
                        "A coach account with this email already exists for this club."
                    )

            if not error:
                connection = get_results_db()
                now = datetime.now(UTC)
                account_id = create_coach_account(
                    connection,
                    email=email,
                    club_slug=tenant.slug,
                    password_hash=generate_password_hash(password),
                    created_at=now.isoformat(),
                )
                token = secrets.token_urlsafe(32)
                create_email_verification_token(
                    connection,
                    coach_account_id=account_id,
                    token_hash=hash_share_token(token),
                    created_at=now.isoformat(),
                    expires_at=(now + timedelta(hours=24)).isoformat(),
                )
                verify_url = external_club_url("verify_email", token=token)
                send_verification_email(
                    to=email,
                    club_name=tenant.display_name,
                    verify_url=verify_url,
                )
                record_audit_event(
                    "member.signup",
                    f"New coach signup created for {email}.",
                    category="membership",
                    club_slug=tenant.slug,
                    actor_type="anonymous",
                    actor_id=account_id,
                    actor_email=email,
                )
                return redirect(url_for("login", registered="1", next=""))

        return render_template(
            "signup.html",
            error=error,
            club_slug=tenant.slug,
            club_name=tenant.display_name,
            allowed_domains=allowed_domains,
            email=email,
        )

    @app.get("/verify-email/<token>")
    @_limit(email_verification_rate_limit, methods=["GET"])
    def verify_email(token: str) -> str | Response:
        connection = get_results_db()
        club_slug = str(request.environ.get("swimresults.club_slug") or "")
        record = consume_email_verification_token(
            connection,
            token_hash=hash_share_token(token),
            consumed_at=datetime.now(UTC).isoformat(),
            club_slug=club_slug,
        )
        if record is None or is_expired(record.get("expires_at")):
            return render_template(
                "verify_email.html",
                success=False,
                club_slug=club_slug,
            ), 403
        mark_coach_email_verified(
            connection,
            int(record["coach_account_id"]),
            verified_at=datetime.now(UTC).isoformat(),
        )
        record_audit_event(
            "member.email_verified",
            "Coach email address verified.",
            category="membership",
            club_slug=str(club_slug or ""),
            actor_type="anonymous",
            actor_id=int(record["coach_account_id"]),
        )
        return render_template(
            "verify_email.html",
            success=True,
            club_slug=club_slug,
        )

    @app.route("/logout", methods=["GET", "POST"])
    def logout() -> Response:
        session.clear()
        return redirect(url_for("login"))

    @app.route("/admin/login", methods=["GET", "POST"])
    @_limit(login_rate_limit, methods=["POST"])
    def admin_login() -> str | Response:
        if is_admin_session():
            return redirect(url_for("admin_dashboard"))
        error = ""
        email = ""
        next_target = request.args.get("next", "")
        if request.method == "POST":
            if not is_valid_csrf():
                return render_template(
                    "admin_login.html",
                    error="Invalid request token.",
                    next_target=next_target,
                    default_email=request.form.get("email", "").strip().lower(),
                ), 400
            email = request.form.get("email", "").strip().lower()
            password = request.form.get("password", "")
            next_target = request.form.get("next", "")

            credentials_valid = is_valid_auth_email(email) and is_bounded_auth_password(
                password
            )
            file_ok = credentials_valid and verify_admin_credentials(email, password)
            db_ok = False
            promoted_account: dict[str, Any] | None = None
            materialized_account_id: int | None = None
            session_admin_role = "owner"
            if credentials_valid and not file_ok:
                # Owner accounts are global identities but retain a home-club row.
                registry = current_app.config.get("TENANT_REGISTRY")
                if registry is not None:
                    for tenant in registry.all():
                        candidate = fetch_coach_account_by_email(
                            get_results_db(), email=email, club_slug=tenant.slug
                        )
                        if (
                            candidate
                            and bool(candidate.get("is_active"))
                            and str(candidate.get("role") or "") == "owner"
                        ):
                            if verify_password_with_optional_pepper(
                                str(candidate.get("password_hash") or ""),
                                password,
                            ):
                                db_ok = True
                                promoted_account = candidate
                                session_admin_role = "owner"
                                break
            else:
                # File-based admin sign-in materializes a coach row with
                # `role='owner'` against the default tenant so the owner
                # exists in the DB as a real role and can be referenced
                # from the admin UI.
                registry = current_app.config.get("TENANT_REGISTRY")
                if registry is not None:
                    default_slug = registry.default.slug
                    file_hash = admin_login_password_hash(email) or ""
                    if file_hash:
                        materialized_account_id = upsert_owner_account(
                            get_results_db(),
                            email=email,
                            password_hash=file_hash,
                            club_slug=default_slug,
                            created_at=datetime.now(UTC).isoformat(),
                            approved_at=datetime.now(UTC).isoformat(),
                        )
                session_admin_role = "owner"

            if file_ok or db_ok:
                session.clear()
                session.permanent = True
                session["auth_role"] = "admin"
                session["admin_email"] = email
                session["admin_account_role"] = session_admin_role
                session["admin_auth_source"] = "file" if file_ok else "database"
                if promoted_account:
                    session["coach_account_id"] = int(
                        promoted_account["coach_account_id"]
                    )
                elif materialized_account_id is not None:
                    session["coach_account_id"] = materialized_account_id
                signed_in_account = fetch_coach_account_by_id(get_results_db(), session.get("coach_account_id"))
                session["auth_revision"] = signed_in_account.get("auth_revision", 0) if signed_in_account else 0
                record_audit_event(
                    "auth.admin_login",
                    f"{session_admin_role.title()} signed in to the admin console.",
                    category="authentication",
                    actor_email=email,
                )
                if is_safe_next_path(next_target):
                    return redirect(next_target)
                return redirect(url_for("admin_dashboard"))
            error = "Invalid admin credentials."

        return render_template(
            "admin_login.html",
            error=error,
            next_target=next_target,
            default_email=email,
        )
