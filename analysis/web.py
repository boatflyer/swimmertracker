from __future__ import annotations

from typing import Any, Callable

from flask import Flask, g, jsonify, request

from infra.request_db import get_results_db
from shared.championship_calendar import contexts_for_age_groups


def register_analysis_routes(
    app: Flask,
    *,
    build_swimmer_analysis_fn: Callable[..., dict[str, Any] | None],
) -> None:
    @app.get("/api/swimmers/<int:swimmer_id>/analysis")
    def swimmer_analysis(swimmer_id: int) -> Any:
        requested_course = request.args.get("course", "").strip()
        requested_age_groups = tuple(dict.fromkeys(request.args.getlist("age_group")))
        age_contexts = contexts_for_age_groups(
            requested_age_groups,
            course=requested_course or None,
        ) if requested_age_groups else ()
        parent_permissions = getattr(g, "parent_permissions", None)
        coach_scope = getattr(g, "coach_scope", None)
        if parent_permissions and parent_permissions.get("scope") == "results_page":
            allowed_age_group = str(parent_permissions.get("allowed_age_group") or "")
            if allowed_age_group:
                age_contexts = contexts_for_age_groups((allowed_age_group,), course=requested_course or None)
        if coach_scope:
            allowed_age_group = str(coach_scope.get("allowed_age_group") or "")
            if allowed_age_group:
                age_contexts = contexts_for_age_groups((allowed_age_group,), course=requested_course or None)
        payload = build_swimmer_analysis_fn(
            get_results_db(),
            swimmer_id,
            event_name=request.args.get("event_name", "").strip(),
            course=requested_course,
            age_contexts=age_contexts,
        )
        if payload is None:
            return jsonify({"error": "Swimmer not found"}), 404

        # Honor the same parent / coach scope filters as the swimmer
        # detail endpoint so a parent with a results_page link can't
        # poke at swimmers outside their gender/age-group restriction.
        swimmer = payload.get("swimmer") or {}

        if parent_permissions and parent_permissions.get("scope") == "results_page":
            allowed_gender = parent_permissions.get("allowed_gender") or ""
            allowed_age_group = parent_permissions.get("allowed_age_group") or ""
            if allowed_gender and swimmer.get("gender") != allowed_gender:
                return jsonify({"error": "Swimmer not found"}), 404
            if allowed_age_group and allowed_age_group not in (swimmer.get("current_groups") or []):
                return jsonify({"error": "Swimmer not found"}), 404

        if coach_scope:
            allowed_gender = str(coach_scope.get("allowed_gender") or "")
            allowed_age_group = str(coach_scope.get("allowed_age_group") or "")
            if allowed_gender and swimmer.get("gender") != allowed_gender:
                return jsonify({"error": "Swimmer not found"}), 404
            if allowed_age_group and allowed_age_group not in (swimmer.get("current_groups") or []):
                return jsonify({"error": "Swimmer not found"}), 404

        return jsonify(payload)
