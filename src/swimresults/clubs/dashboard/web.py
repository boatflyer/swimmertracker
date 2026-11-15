from __future__ import annotations

from flask import (
    Flask,
    Response,
    current_app,
    redirect,
    render_template,
    request,
    session,
    g,
)

from swimresults.access.context import effective_auth_role, is_family_preview
from swimresults.platform.request_db import current_tenant, get_results_db
from swimresults.platform.public_demo import demo_directory
from swimresults.clubs.dashboard.repository import fetch_dashboard_snapshot
from swimresults.clubs.dashboard.service import build_dashboard_summary


def register_dashboard_routes(app: Flask) -> None:
    def public_home() -> str:
        return render_template("home.html", demo_available=demo_directory() is not None, show_nav=False)

    def render_coach_dashboard() -> str:
        tenant = current_tenant()
        can_upload = (
            bool(g.get("coach_scope", {}).get("can_upload", True))
            if getattr(g, "coach_scope", None)
            else True
        )
        is_admin_or_owner = bool(
            session.get("auth_role") == "admin"
            or session.get("coach_account_role") in {"admin", "owner"}
        )
        return render_template(
            "dashboard.html",
            dashboard=build_dashboard_summary(
                get_results_db(),
                club_slug=tenant.slug,
                fetch_snapshot_fn=fetch_dashboard_snapshot,
                can_upload=can_upload,
                is_admin_or_owner=is_admin_or_owner,
            ),
            message=request.args.get("message", ""),
        )

    @app.get("/")
    def index() -> str | Response:
        explicit_slug = request.environ.get("swimresults.club_slug")
        if not explicit_slug:
            if session.get("auth_role") == "admin":
                return redirect("/admin/")
            tenant_slug = session.get("tenant_slug")
            registry = current_app.config.get("TENANT_REGISTRY")
            tenant = (
                registry.lookup(tenant_slug)
                if registry is not None and isinstance(tenant_slug, str)
                else None
            )
            if tenant is not None and session.get("auth_role") == "coach":
                return redirect(f"/club/{tenant.slug}/")
            if tenant is not None and session.get("auth_role") == "parent":
                if session.get("parent_share_scope") == "results_page":
                    return redirect(f"/club/{tenant.slug}/")
                if session.get("parent_share_scope") in {
                    "spreadsheet_all",
                    "spreadsheet_group",
                }:
                    return redirect(f"/club/{tenant.slug}/spreadsheet")
            return public_home()

        auth_role = effective_auth_role()
        tenant_matches_session = is_family_preview() or session.get("tenant_slug") == current_tenant().slug
        if auth_role == "admin":
            return render_coach_dashboard()
        if auth_role == "coach" and tenant_matches_session:
            return render_coach_dashboard()
        if auth_role == "parent" and tenant_matches_session:
            if g.get("parent_permissions", {}).get("scope") == "results_page":
                return render_template("index.html")
            return Response("Forbidden", status=403)
        return public_home()

    @app.get("/dashboard")
    def coach_dashboard() -> str:
        return render_coach_dashboard()
