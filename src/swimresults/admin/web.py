from __future__ import annotations
from swimresults.clubs.service import refresh_tenant_configuration

import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from flask import (
    Flask,
    Response,
    make_response,
    current_app,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

from swimresults.admin.audit.service import record_audit_event
from swimresults.clubs.repository import (
    create_club,
    delete_club,
    fetch_club_by_slug,
    list_clubs,
    update_club,
)
from swimresults.clubs.service import normalize_club_form
from swimresults.platform.request_db import get_results_db
from swimresults.platform.runtime_metrics import RuntimeMetrics
from swimresults.shared.web_security import is_valid_csrf_request
from swimresults.access.admin_login import verify_admin_credentials
from swimresults.access.repository import fetch_coach_account_by_id
from swimresults.access.admin_login import verify_password_with_optional_pepper

from swimresults.admin.service import build_diagnostics


def register_adminpanel_routes(app: Flask, *, csrf_enabled: bool = True) -> None:
    def runtime_metrics() -> RuntimeMetrics:
        metrics = current_app.extensions.get("swimresults_runtime_metrics")
        if not isinstance(metrics, RuntimeMetrics):
            metrics = RuntimeMetrics()
            current_app.extensions["swimresults_runtime_metrics"] = metrics
        return metrics

    def owner_required() -> Response | None:
        if (
            session.get("auth_role") == "admin"
            and session.get("admin_account_role") == "owner"
        ):
            return None
        return Response("Owner privileges required.", status=403)

    def render_club_form(*, club: dict[str, Any] | None, error: str = "") -> str:
        return render_template(
            "admin_club_form.html",
            club=club,
            error=error,
            is_new=club is None,
        )

    def validate_unique_configuration(
        connection: Any,
        values: dict[str, str],
        *,
        exclude_club_id: int | None = None,
    ) -> None:
        requested_domains = {
            item for item in values["coach_email_domains"].split(",") if item
        }
        for row in list_clubs(connection):
            if exclude_club_id is not None and int(row["club_id"]) == exclude_club_id:
                continue
            if values["slug"] == str(row.get("namespace_slug") or ""):
                raise ValueError(
                    "That slug is reserved by an existing club's data namespace."
                )
            existing_domains = {
                item
                for item in str(row.get("coach_email_domains") or "").split(",")
                if item
            }
            overlap = sorted(requested_domains & existing_domains)
            if overlap:
                raise ValueError(
                    f"Coach email domain already belongs to another club: {overlap[0]}."
                )

    @app.get("/admin/clubs/new")
    def admin_club_new() -> str | Response:
        denied = owner_required()
        return denied or render_club_form(club=None)

    @app.post("/admin/clubs")
    def admin_club_create() -> str | Response:
        denied = owner_required()
        if denied is not None:
            return denied
        if not is_valid_csrf_request(enabled=csrf_enabled):
            return Response("Invalid request token.", status=400)
        raw = {
            "slug": request.form.get("slug", ""),
            "display_name": request.form.get("display_name", ""),
            "team_codes": request.form.get("team_codes", ""),
            "coach_email_domains": request.form.get("coach_email_domains", ""),
        }
        try:
            values = normalize_club_form(**raw)
            connection = get_results_db()
            validate_unique_configuration(connection, values)
            create_club(
                connection,
                namespace_slug=values["slug"],
                created_at=datetime.now(UTC).isoformat(),
                created_by=str(session.get("admin_email") or "owner"),
                **values,
            )
            refresh_tenant_configuration(current_app, connection)
        except ValueError as error:
            return render_club_form(club=raw, error=str(error)), 400
        except sqlite3.IntegrityError:
            return render_club_form(
                club=raw,
                error="That slug is already in use or reserved by an existing club.",
            ), 400

        record_audit_event(
            "club.created",
            f"Created club {values['display_name']} ({values['slug']}).",
            category="administration",
            club_slug=values["slug"],
            metadata={
                "team_codes": values["team_codes"],
                "coach_email_domains": values["coach_email_domains"],
            },
        )
        return redirect(url_for("admin_dashboard"))

    @app.get("/admin/clubs/<slug>/edit")
    def admin_club_edit(slug: str) -> str | Response:
        denied = owner_required()
        if denied is not None:
            return denied
        club = fetch_club_by_slug(get_results_db(), slug)
        if club is None:
            return Response("Club not found.", status=404)
        return render_club_form(club=club)

    @app.post("/admin/clubs/<slug>")
    def admin_club_update(slug: str) -> str | Response:
        denied = owner_required()
        if denied is not None:
            return denied
        if not is_valid_csrf_request(enabled=csrf_enabled):
            return Response("Invalid request token.", status=400)
        connection = get_results_db()
        club = fetch_club_by_slug(connection, slug)
        if club is None:
            return Response("Club not found.", status=404)
        raw = {
            "slug": request.form.get("slug", ""),
            "display_name": request.form.get("display_name", ""),
            "team_codes": request.form.get("team_codes", ""),
            "coach_email_domains": request.form.get("coach_email_domains", ""),
        }
        try:
            values = normalize_club_form(**raw)
            validate_unique_configuration(
                connection,
                values,
                exclude_club_id=int(club["club_id"]),
            )
            update_club(
                connection,
                int(club["club_id"]),
                updated_at=datetime.now(UTC).isoformat(),
                **values,
            )
            refresh_tenant_configuration(current_app, connection)
        except ValueError as error:
            return render_club_form(club={**club, **raw}, error=str(error)), 400
        except sqlite3.IntegrityError:
            return render_club_form(
                club={**club, **raw}, error="That slug is already in use."
            ), 400

        record_audit_event(
            "club.updated",
            f"Updated club {values['display_name']} ({slug} → {values['slug']}).",
            category="administration",
            club_slug=values["slug"],
            metadata={
                "previous_slug": slug,
                "team_codes": values["team_codes"],
                "coach_email_domains": values["coach_email_domains"],
            },
        )
        return redirect(url_for("admin_dashboard"))

    @app.post("/admin/clubs/<slug>/delete")
    def admin_club_delete(slug: str) -> str | Response:
        denied = owner_required()
        if denied is not None:
            return denied
        if not is_valid_csrf_request(enabled=csrf_enabled):
            return Response("Invalid request token.", status=400)
        connection = get_results_db()
        club = fetch_club_by_slug(connection, slug)
        if club is None:
            return Response("Club not found.", status=404)
        confirmation = " ".join(request.form.get("confirm_name", "").split())
        if confirmation != str(club["display_name"]):
            return render_club_form(
                club=club,
                error=f"Type {club['display_name']} exactly to confirm deletion.",
            ), 400
        try:
            deleted = delete_club(connection, int(club["club_id"]))
            refresh_tenant_configuration(current_app, connection)
        except ValueError as error:
            return render_club_form(club=club, error=str(error)), 400

        record_audit_event(
            "club.deleted",
            f"Deleted club configuration for {deleted['display_name']} ({deleted['slug']}).",
            category="administration",
            club_slug=str(deleted["slug"]),
            metadata={
                "namespace_slug": deleted["namespace_slug"],
                "deleted_account_count": deleted["deleted_account_count"],
                "meet_data_retained": True,
            },
        )
        return redirect(url_for("admin_dashboard"))

    @app.post("/admin/restart")
    def admin_app_restart() -> Response:
        denied = owner_required()
        if denied is not None:
            return denied
        if not is_valid_csrf_request(enabled=csrf_enabled):
            return Response("Invalid request token.", status=400)
        if request.form.get("confirmation", "") != "RESTART":
            return Response("Type RESTART exactly to confirm.", status=400)
        password = request.form.get("password", "")
        email = str(session.get("admin_email") or "").strip().lower()
        source = str(session.get("admin_auth_source") or "")
        password_ok = False
        if source == "file":
            password_ok = verify_admin_credentials(email, password)
        else:
            account_id = session.get("coach_account_id")
            account = (
                fetch_coach_account_by_id(get_results_db(), account_id)
                if isinstance(account_id, int)
                else None
            )
            password_ok = bool(
                account
                and str(account.get("email") or "").strip().lower() == email
                and str(account.get("role") or "") == "owner"
                and verify_password_with_optional_pepper(
                    str(account.get("password_hash") or ""), password
                )
            )
        if not password_ok:
            record_audit_event(
                "application.restart_denied",
                "Rejected an app restart because owner reauthentication failed.",
                category="security",
                level="warning",
                status_code=403,
            )
            return Response("Current owner password is incorrect.", status=403)
        requester = current_app.config.get("APP_RESTART_REQUESTER")
        if not callable(requester):
            return Response(
                "App restart is unavailable outside the managed production service.",
                status=503,
            )
        record_audit_event(
            "application.restart_requested",
            "The owner requested a managed restart of the web app process.",
            category="administration",
        )
        if requester() is False:
            return Response("An app restart is already pending.", status=409)
        return Response(
            "The Swimresults app is restarting. Reload this page in a few seconds.",
            status=202,
        )

    @app.get("/admin/diagnostics")
    def admin_diagnostics() -> Response:
        runtime_metrics().activate()
        registry = current_app.config["TENANT_REGISTRY"]
        before_id = request.args.get("before", type=int)
        payload = build_diagnostics(
            get_results_db(),
            registry=registry,
            results_db_path=Path(current_app.config["RESULTS_DB_PATH"]),
            standards_db_path=Path(current_app.config["STANDARDS_DB_PATH"]),
            started_at=current_app.config["APP_STARTED_AT"],
            level=str(request.args.get("level") or "").lower(),
            club_slug=str(request.args.get("club") or ""),
            action=str(request.args.get("action") or ""),
            before_id=before_id if before_id is not None and 0 < before_id < 2**63 else None,
        )
        response = make_response(render_template("admin_diagnostics.html", admin_section="diagnostics", **payload))
        response.cache_control.no_store = True
        response.cache_control.private = True
        return response

    @app.get("/admin/diagnostics/metrics")
    def admin_diagnostics_metrics() -> Response:
        response = jsonify(runtime_metrics().sample())
        response.cache_control.no_store = True
        return response
