from __future__ import annotations

from typing import Any, Callable

from flask import Flask, Response, current_app, redirect, render_template, request, session

from infra.request_db import current_tenant, get_results_db


def register_dashboard_routes(
    app: Flask,
    *,
    build_dashboard_summary_fn: Callable[..., dict[str, Any]],
    fetch_dashboard_snapshot_fn: Callable[..., dict[str, Any]],
) -> None:
    def club_selection() -> str:
        registry = current_app.config.get("TENANT_REGISTRY")
        clubs: list[dict[str, str]] = []
        if registry is not None:
            for tenant in registry.all():
                clubs.append(
                    {
                        "slug": tenant.slug,
                        "name": tenant.display_name,
                        "login_url": f"/club/{tenant.slug}/login",
                        "signup_url": f"/club/{tenant.slug}/signup",
                    }
                )
        return render_template("club_select.html", clubs=clubs)

    def render_coach_dashboard() -> str:
        tenant = current_tenant()
        return render_template(
            "dashboard.html",
            dashboard=build_dashboard_summary_fn(
                get_results_db(),
                club_slug=tenant.slug,
                fetch_snapshot_fn=fetch_dashboard_snapshot_fn,
            ),
        )

    @app.get("/")
    def index() -> str | Response:
        explicit_slug = request.environ.get("swimresults.club_slug")
        if not explicit_slug:
            tenant_slug = session.get("tenant_slug")
            registry = current_app.config.get("TENANT_REGISTRY")
            tenant = registry.lookup(tenant_slug) if registry is not None and isinstance(tenant_slug, str) else None
            if tenant is not None and session.get("auth_role") == "coach":
                return redirect(f"/club/{tenant.slug}/")
            if tenant is not None and session.get("auth_role") == "parent":
                if session.get("parent_share_scope") == "results_page":
                    return redirect(f"/club/{tenant.slug}/")
                if session.get("parent_share_scope") in {"spreadsheet_all", "spreadsheet_group"}:
                    return redirect(f"/club/{tenant.slug}/spreadsheet")
            return club_selection()

        auth_role = session.get("auth_role")
        tenant_matches_session = session.get("tenant_slug") == current_tenant().slug
        if auth_role == "admin":
            return render_coach_dashboard()
        if auth_role == "coach" and tenant_matches_session:
            return render_coach_dashboard()
        if auth_role == "parent" and tenant_matches_session:
            if session.get("parent_share_scope") == "results_page":
                return render_template("index.html")
            return Response("Forbidden", status=403)
        return club_selection()

    @app.get("/dashboard")
    def coach_dashboard() -> str:
        return render_coach_dashboard()
