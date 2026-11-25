from __future__ import annotations
from swimresults.shared.constants import AGE_GROUPS as age_groups
from swimresults.access.context import forbidden_response
from swimresults.access.context import format_datetime_label
from swimresults.access.context import is_admin_session
from swimresults.access.context import is_club_admin_session
from swimresults.access.context import is_valid_csrf
from swimresults.access.context import scope_age_groups


from datetime import UTC, datetime

from typing import Any

from flask import (
    Response,
    current_app,
    make_response,
    redirect,
    render_template,
    request,
    session,
    url_for,
)


from swimresults.admin.audit.service import record_audit_event
from swimresults.admin.service import build_activity

from swimresults.access.repository import (
    delete_coach_account,
    fetch_coach_account_by_id,
    list_coach_accounts,
    list_coach_accounts_by_club,
    set_coach_account_active,
    set_coach_account_role,
    set_coach_account_scope,
)


from swimresults.platform.request_db import current_tenant, get_results_db
from swimresults.results.standards.service import list_standard_sets
from swimresults.shared.branding import theme_choices
from swimresults.clubs.repository import fetch_current_club
from swimresults.clubs.branding.service import branding_profile
from swimresults.access.invitations.service import invitation_details


def register_management_routes(app):

    @app.get("/admin")
    @app.get("/admin/")
    def admin_dashboard() -> str | Response:
        section = request.args.get("section")
        if section == "activity":
            filters = {
                name: request.args.get(name, "").strip()[:limit]
                for name, limit in (("club", 32), ("action", 100), ("actor", 254), ("date_from", 10), ("date_through", 10))
            }
            before_id = request.args.get("before", type=int)
            if before_id is not None and not 0 < before_id < 2**63:
                before_id = None
            response = make_response(render_template(
                "admin_activity.html", admin_section="activity",
                **build_activity(get_results_db(), filters, before_id),
            ))
            response.cache_control.no_store = True
            response.cache_control.private = True
            return response
        registry = current_app.config.get("TENANT_REGISTRY")
        clubs: list[dict[str, str]] = []
        if registry is not None:
            for tenant in registry.all():
                clubs.append(
                    {
                        "slug": tenant.slug,
                        "name": tenant.display_name,
                        "dashboard_url": f"/club/{tenant.slug}/",
                        "results_url": f"/club/{tenant.slug}/team-results/swimmers",
                        "spreadsheet_url": f"/club/{tenant.slug}/spreadsheet",
                        "share_links_url": f"/club/{tenant.slug}/share-links",
                        "manage_url": f"/club/{tenant.slug}/manage",
                        "orphan_results_url": f"/club/{tenant.slug}/meets/orphan-results",
                        "edit_url": url_for("admin_club_edit", slug=tenant.slug),
                    }
                )
        accounts = [
            row
            for row in list_coach_accounts(get_results_db())
            if row.get("is_active") or row.get("email_verified_at")
        ]
        for row in accounts:
            row["created_at_display"] = format_datetime_label(row.get("created_at"))
            row["approved_at_display"] = format_datetime_label(row.get("approved_at"))
        admin_email = str(session.get("admin_email") or "").strip().lower()
        preferred_slug = next(
            (
                str(row.get("club_slug") or "")
                for row in accounts
                if str(row.get("email") or "").strip().lower() == admin_email
            ),
            "",
        )
        preferred_club = next(
            (club for club in clubs if club["slug"] == preferred_slug), None
        )
        return render_template(
            "admin_dashboard.html",
            admin_section="coaches" if section == "coaches" else "clubs",
            clubs=clubs,
            accounts=accounts,
            preferred_club=preferred_club,
        )

    def _club_write_target_allowed(account: dict[str, Any]) -> bool:
        # Sensitive guardrail: club manage endpoints can only mutate accounts
        # within the active tenant, and never owner rows.
        if str(account.get("club_slug") or "") != current_tenant().slug:
            return False
        if str(account.get("role") or "coach") == "owner":
            return False
        return True

    def _club_manage_is_self_target(account: dict[str, Any]) -> bool:
        actor_id = session.get("coach_account_id")
        if not isinstance(actor_id, int):
            return False
        return int(account.get("coach_account_id") or 0) == actor_id

    @app.post("/admin/coaches/<int:coach_account_id>/approve")
    def admin_coach_approve(coach_account_id: int) -> Response:
        return Response("Use the club Manage page to approve requests.", status=403)

    @app.post("/admin/coaches/<int:coach_account_id>/revoke")
    def admin_coach_revoke(coach_account_id: int) -> Response:
        return Response("Use the club Manage page to modify accounts.", status=403)

    @app.post("/admin/coaches/<int:coach_account_id>/promote")
    def admin_coach_promote(coach_account_id: int) -> Response:
        return Response("Use the club Manage page to modify roles.", status=403)

    @app.get("/manage")
    def club_manage() -> str | Response:
        if not (is_admin_session() or is_club_admin_session()):
            return forbidden_response()
        connection = get_results_db()
        accounts = [
            row
            for row in list_coach_accounts_by_club(
                connection, club_slug=current_tenant().slug
            )
            if row.get("is_active") or row.get("email_verified_at")
        ]
        for row in accounts:
            row["created_at_display"] = format_datetime_label(row.get("created_at"))
            row["approved_at_display"] = format_datetime_label(row.get("approved_at"))
        pending = [
            row
            for row in accounts
            if not row.get("is_active") and row.get("email_verified_at")
        ]
        branding = branding_profile(connection)
        themes = theme_choices()
        invitations = invitation_details(connection)
        for item in invitations:
            item["expires_at_display"] = format_datetime_label(item["expires_at"])
        return render_template(
            "club_manage.html",
            branding_themes=themes,
            club_configuration=fetch_current_club(connection),
            current_tenant_slug=current_tenant().slug.upper(),
            branding_editor={"display_name": branding.display_name, "short_name": branding.short_name,
                             "theme_key": branding.theme_key, "themes": themes,
                             "logo_url": url_for("branding_logo", v=branding.revision) if branding.has_logo else ""},
            invitations=invitations,
            accounts=accounts,
            pending_count=len(pending),
            age_groups=age_groups,
            standard_sets=list_standard_sets(connection, include_removed=True),
        )

    @app.post("/manage/coaches/<int:coach_account_id>/approve")
    def club_manage_approve(coach_account_id: int) -> Response:
        if not is_valid_csrf():
            return Response("Invalid request token.", status=400)
        connection = get_results_db()
        account = fetch_coach_account_by_id(connection, coach_account_id)
        if account is None:
            return Response("Coach account not found.", status=404)
        if not _club_write_target_allowed(account):
            return Response("Account is outside this club or protected.", status=403)
        if not account.get("email_verified_at"):
            return Response(
                "Email verification is required before approval.", status=400
            )
        set_coach_account_active(
            connection,
            coach_account_id,
            is_active=True,
            approved_at=datetime.now(UTC).isoformat(),
        )
        record_audit_event(
            "member.approved",
            f"Approved coach account {account.get('email')}.",
            category="membership",
            metadata={
                "target_account_id": coach_account_id,
                "target_email": account.get("email"),
            },
        )
        return redirect(url_for("club_manage", section="coaches"))

    @app.post("/manage/coaches/<int:coach_account_id>/deny")
    def club_manage_deny(coach_account_id: int) -> Response:
        if not is_valid_csrf():
            return Response("Invalid request token.", status=400)
        connection = get_results_db()
        account = fetch_coach_account_by_id(connection, coach_account_id)
        if account is None:
            return Response("Coach account not found.", status=404)
        if not _club_write_target_allowed(account):
            return Response("Account is outside this club or protected.", status=403)
        if bool(account.get("is_active")):
            return Response("Only pending signups can be denied.", status=400)
        delete_coach_account(connection, coach_account_id)
        record_audit_event(
            "member.denied",
            f"Denied pending coach signup {account.get('email')}.",
            category="membership",
            metadata={
                "target_account_id": coach_account_id,
                "target_email": account.get("email"),
            },
        )
        return redirect(url_for("club_manage", section="coaches"))

    @app.post("/manage/coaches/<int:coach_account_id>/role")
    def club_manage_set_role(coach_account_id: int) -> Response:
        if not is_valid_csrf():
            return Response("Invalid request token.", status=400)
        target_role = str(request.form.get("target_role") or "").strip().lower()
        if target_role not in {"coach", "admin"}:
            return Response("Unsupported role.", status=400)

        connection = get_results_db()
        account = fetch_coach_account_by_id(connection, coach_account_id)
        if account is None:
            return Response("Coach account not found.", status=404)
        if not _club_write_target_allowed(account):
            return Response("Account is outside this club or protected.", status=403)
        if _club_manage_is_self_target(account):
            return Response("You cannot modify your own role.", status=400)
        if str(account.get("role") or "coach") == target_role:
            return redirect(url_for("club_manage", section="coaches"))
        set_coach_account_role(connection, coach_account_id, role=target_role)
        record_audit_event(
            "member.role_changed",
            f"Changed {account.get('email')} from {account.get('role')} to {target_role}.",
            category="membership",
            metadata={
                "target_account_id": coach_account_id,
                "target_email": account.get("email"),
                "new_role": target_role,
            },
        )
        return redirect(url_for("club_manage", section="coaches"))

    @app.post("/manage/coaches/<int:coach_account_id>/remove")
    def club_manage_remove(coach_account_id: int) -> Response:
        if not is_valid_csrf():
            return Response("Invalid request token.", status=400)
        connection = get_results_db()
        account = fetch_coach_account_by_id(connection, coach_account_id)
        if account is None:
            return Response("Coach account not found.", status=404)
        if not _club_write_target_allowed(account):
            return Response("Account is outside this club or protected.", status=403)
        if _club_manage_is_self_target(account):
            return Response("You cannot remove your own account.", status=400)
        delete_coach_account(connection, coach_account_id)
        record_audit_event(
            "member.removed",
            f"Removed coach account {account.get('email')}.",
            category="membership",
            metadata={
                "target_account_id": coach_account_id,
                "target_email": account.get("email"),
            },
        )
        return redirect(url_for("club_manage", section="coaches"))

    @app.post("/manage/coaches/<int:coach_account_id>/scope")
    def club_manage_set_scope(coach_account_id: int) -> Response:
        if not is_valid_csrf():
            return Response("Invalid request token.", status=400)

        access_mode = str(request.form.get("scope_access") or "").strip().lower()
        access_modes = {
            "full": (True, True, True),
            "view_share": (True, True, False),
            "view_upload": (True, False, True),
            "view_only": (True, False, False),
            "none": (False, False, False),
        }
        if access_mode not in access_modes:
            return Response("Unsupported access scope.", status=400)
        can_view, can_share, can_upload = access_modes[access_mode]
        can_manage_meets = request.form.get("scope_can_manage_meets") == "on"
        allowed_gender = str(request.form.get("scope_gender") or "").strip().upper()
        allowed_age_group = str(request.form.get("scope_age_group") or "").strip()
        if allowed_gender not in {"", "M", "F"}:
            return Response("Unsupported gender scope.", status=400)
        if allowed_age_group and allowed_age_group not in scope_age_groups:
            return Response("Unsupported age-group scope.", status=400)
        if can_share and not can_view:
            return Response("Share scope requires view scope.", status=400)

        connection = get_results_db()
        account = fetch_coach_account_by_id(connection, coach_account_id)
        if account is None:
            return Response("Coach account not found.", status=404)
        if not _club_write_target_allowed(account):
            return Response("Account is outside this club or protected.", status=403)
        if str(account.get("role") or "coach") != "coach":
            return Response("Scope edits apply to coach accounts only.", status=400)

        set_coach_account_scope(
            connection,
            coach_account_id,
            can_view=can_view,
            can_share=can_share,
            can_upload=can_upload,
            can_manage_meets=can_manage_meets,
            allowed_gender=allowed_gender,
            allowed_age_group=allowed_age_group,
        )
        record_audit_event(
            "member.scope_changed",
            f"Updated access scope for {account.get('email')}.",
            category="membership",
            metadata={
                "target_account_id": coach_account_id,
                "target_email": account.get("email"),
                "can_view": can_view,
                "can_share": can_share,
                "can_upload": can_upload,
                "can_manage_meets": can_manage_meets,
                "gender": allowed_gender,
                "age_group": allowed_age_group,
            },
        )
        return redirect(url_for("club_manage", section="coaches"))
