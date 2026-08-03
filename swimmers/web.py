from __future__ import annotations

from typing import Any, Callable

from flask import Flask, Response, g, jsonify, render_template, request, session

from infra.request_db import get_results_db


def register_swimmer_routes(
    app: Flask,
    *,
    fetch_swimmer_summaries_fn: Callable[..., list[dict[str, Any]]],
    fetch_swimmer_detail_fn: Callable[..., dict[str, Any] | None],
) -> None:
    @app.get("/team-results/swimmers")
    @app.get("/results")
    def results_page() -> str:
        auth_role = session.get("auth_role")
        if auth_role == "parent" and session.get("parent_share_scope") != "results_page":
            return Response("Forbidden", status=403)
        return render_template("index.html")

    @app.get("/api/swimmers")
    def swimmers() -> Any:
        gender = request.args.get("gender", "")
        age_group = request.args.get("age_group", "")
        parent_permissions = getattr(g, "parent_permissions", None)
        coach_scope = getattr(g, "coach_scope", None)
        if parent_permissions and parent_permissions.get("scope") == "results_page":
            gender = parent_permissions.get("allowed_gender") or gender
            age_group = parent_permissions.get("allowed_age_group") or age_group
        if coach_scope:
            gender = str(coach_scope.get("allowed_gender") or "") or gender
            age_group = str(coach_scope.get("allowed_age_group") or "") or age_group
        payload = fetch_swimmer_summaries_fn(
            get_results_db(),
            search=request.args.get("search", ""),
            gender=gender,
            age_group=age_group,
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
        parent_permissions = getattr(g, "parent_permissions", None)
        if parent_permissions and parent_permissions.get("scope") == "results_page":
            swimmer = payload.get("swimmer") or {}
            allowed_gender = parent_permissions.get("allowed_gender") or ""
            allowed_age_group = parent_permissions.get("allowed_age_group") or ""
            if allowed_gender and swimmer.get("gender") != allowed_gender:
                return jsonify({"error": "Swimmer not found"}), 404
            if allowed_age_group and swimmer.get("age_group") != allowed_age_group:
                return jsonify({"error": "Swimmer not found"}), 404
        coach_scope = getattr(g, "coach_scope", None)
        if coach_scope:
            swimmer = payload.get("swimmer") or {}
            allowed_gender = str(coach_scope.get("allowed_gender") or "")
            allowed_age_group = str(coach_scope.get("allowed_age_group") or "")
            if allowed_gender and swimmer.get("gender") != allowed_gender:
                return jsonify({"error": "Swimmer not found"}), 404
            if allowed_age_group and swimmer.get("age_group") != allowed_age_group:
                return jsonify({"error": "Swimmer not found"}), 404
        return jsonify(payload)
