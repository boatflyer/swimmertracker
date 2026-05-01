from __future__ import annotations

from typing import Any, Callable

from flask import Flask, g, jsonify, request

from infra.request_db import get_results_db


def register_analysis_routes(
    app: Flask,
    *,
    build_swimmer_analysis_fn: Callable[..., dict[str, Any] | None],
) -> None:
    @app.get("/api/swimmers/<int:swimmer_id>/analysis")
    def swimmer_analysis(swimmer_id: int) -> Any:
        payload = build_swimmer_analysis_fn(
            get_results_db(),
            swimmer_id,
            event_name=request.args.get("event_name", "").strip(),
            course=request.args.get("course", "").strip(),
        )
        if payload is None:
            return jsonify({"error": "Swimmer not found"}), 404

        # Honor the same parent / coach scope filters as the swimmer
        # detail endpoint so a parent with a results_page link can't
        # poke at swimmers outside their gender/age-group restriction.
        swimmer = payload.get("swimmer") or {}

        parent_permissions = getattr(g, "parent_permissions", None)
        if parent_permissions and parent_permissions.get("scope") == "results_page":
            allowed_gender = parent_permissions.get("allowed_gender") or ""
            allowed_age_group = parent_permissions.get("allowed_age_group") or ""
            if allowed_gender and swimmer.get("gender") != allowed_gender:
                return jsonify({"error": "Swimmer not found"}), 404
            if allowed_age_group and swimmer.get("age_group") != allowed_age_group:
                return jsonify({"error": "Swimmer not found"}), 404

        coach_scope = getattr(g, "coach_scope", None)
        if coach_scope:
            allowed_gender = str(coach_scope.get("allowed_gender") or "")
            allowed_age_group = str(coach_scope.get("allowed_age_group") or "")
            if allowed_gender and swimmer.get("gender") != allowed_gender:
                return jsonify({"error": "Swimmer not found"}), 404
            if allowed_age_group and swimmer.get("age_group") != allowed_age_group:
                return jsonify({"error": "Swimmer not found"}), 404

        return jsonify(payload)
