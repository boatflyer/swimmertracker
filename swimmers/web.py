from __future__ import annotations

from typing import Any, Callable

from flask import Flask, Response, current_app, jsonify, render_template, request, session

from infra.request_db import get_results_db


def register_swimmer_routes(
    app: Flask,
    *,
    fetch_swimmer_summaries_fn: Callable[..., list[dict[str, Any]]],
    fetch_swimmer_detail_fn: Callable[..., dict[str, Any] | None],
) -> None:
    @app.get("/")
    def index() -> str:
        auth_role = session.get("auth_role")
        if auth_role == "coach":
            return render_template("index.html")
        if auth_role == "parent":
            if session.get("parent_share_scope") == "results_page":
                return render_template("index.html")
            return Response("Forbidden", status=403)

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

    @app.get("/results")
    def results_page() -> str:
        auth_role = session.get("auth_role")
        if auth_role == "parent" and session.get("parent_share_scope") != "results_page":
            return Response("Forbidden", status=403)
        return render_template("index.html")

    @app.get("/api/swimmers")
    def swimmers() -> Any:
        payload = fetch_swimmer_summaries_fn(
            get_results_db(),
            search=request.args.get("search", ""),
            gender=request.args.get("gender", ""),
            age_group=request.args.get("age_group", ""),
        )
        return jsonify({"swimmers": payload})

    @app.get("/api/swimmers/<int:swimmer_id>")
    def swimmer_detail(swimmer_id: int) -> Any:
        payload = fetch_swimmer_detail_fn(
            get_results_db(),
            swimmer_id,
            event_search=request.args.get("event_search", ""),
            course=request.args.get("course", ""),
            season_id=request.args.get("season_id", ""),
            pb_only=request.args.get("pb_only", "").lower() in {"1", "true", "yes", "on"},
        )
        if payload is None:
            return jsonify({"error": "Swimmer not found"}), 404
        return jsonify(payload)
